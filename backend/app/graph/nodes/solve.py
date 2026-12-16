"""求解节点 —— W3 · S4 的**真实现**（`docs/02 §4.2` 的"检索 → 求解 → `steps[]`"）。

职责边界照旧（`docs/03 §3.2` 第 2 条）：本节点**不算数、不判定对错、不匹配错因** ——
它只做「取输入 → 调 `retrieval` / `llm` → 把回答装成 `artifact` → 落事件」。
真正的计算在 ``tools/`` 的 SymPy 手段里，由 **verify 节点**调用（`docs/03 §4`）。

**两类产出，按意图分支**（`docs/02 §4.2-7`：只有 `solve` 是解答，受"步骤 ≥ 3"约束）：

| 情形 | `artifact.kind` | 形状 |
|---|---|---|
| 意图 = `solve` **且**解析出 ≥ 3 步 | `solution` | `{title?, steps[], cite_id?}` —— ★ **F2 结构断言的第一处落点** |
| 其余（含 `solve` 但模型没给出可用步骤） | `explanation` | `{title?, body}` —— **降级如实发生在事件里**（`node.end.summary` 写明原因） |

★ **绝不用占位步骤凑数**（`docs/06 §14.3` 卡 W4「不做什么」的同一条精神：下界是地板，
凑数等于把地板作废）—— 凑不出 3 步就不发 `solution`。

**出处**：`cite_id` 取自 `retrieval` 的命中；**无命中一律 `None`**，**不得凭记忆编造章节号**
（F10 · N2）。检索算法属 W4，因此现在 `retrieval` 恒 `cite_unavailable` ⇒ 这一格现在恒 `None`。

**重算（上限 1 次）**：`state["recompute_attempt"]=1` 时换一条策略（`docs/02 §4.2-4`：
重算 = **换一条策略重新求解**，不是同一次调用的重试采样）。

允许调用的工具由注册表决定（`graph/registry.py`）：`retrieval` · `llm`。
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Mapping

from app.graph.state import (
    NodeContext,
    elapsed_ms,
    emit_node_end,
    emit_node_start,
    emit_tool_call,
    emit_tool_result,
    endpoint_label,
    prompt_query,
    tool_update,
)
from app.tools import retrieval as retrieval_tool
from app.rag import search as rag_search

LABEL = "求解"

#: F2 的结构断言下界（契约 `artifactPayload(kind="solution").steps.minItems`）。
MIN_STEPS = 3

#: `solutionStep` 的 `explanation` / `formula` 上界（契约 maxLength）。
STEP_FIELD_MAX = 300

#: `explanation.body` 的上界（契约 maxLength）。
BODY_MAX = 8000

#: `title` 的上界（契约 maxLength）。
TITLE_MAX = 120

#: 交给 verify 的表达式 / 答案的宽度上限（与 `tools.expression.MAX_EXPRESSION_LENGTH` 对齐）。
EXPRESSION_MAX = 2000
EVIDENCE_LIMIT = 3
EVIDENCE_EXCERPT_MAX = 1200

NO_COURSE_EVIDENCE = "未找到课程依据，无法基于当前课程语料作答。"
CITATION_REJECTED = "回答未通过课程引用校验，不能作为有依据的课程回答展示。"

_SYSTEM_PROMPT = (
    "你是概率论助教。**只输出一个 JSON 对象**，不要输出任何其它字符：\n"
    '{"title": "一句话标题", "answer": "最终结果", '
    '"expression": "可被 SymPy 独立重算的表达式（纯数值或代数式，不含中文、不含单位）", '
    '"citations": [{"cite_id": "课程证据中实际使用的 cite_id", "quote": "从该证据正文逐字摘录的短句"}], '
    '"steps": [{"explanation": "这一步的说明", "formula": "这一步的式子"}], '
    '"decomposition": {"known": "已知条件", "asked": "所求", '
    '"model_id": "pt_ 开头的题型 ID；无法判定时为 null", "note": "可选说明"}}\n'
    f"steps 至少 {MIN_STEPS} 步；每步的 explanation 与 formula 都必须非空。\n"
)

#: `content/types.json` —— F17 的 `model_id` 必须命中这里（不得由模型现编）。
_TYPES_PATH = Path(__file__).resolve().parents[4] / "content" / "types.json"
_TYPE_IDS: "frozenset[str] | None" = None

#: 重算时的"换一条策略"提示（`docs/02 §4.2-4`）。
STRATEGY_HINTS: "dict[int, str]" = {
    0: "用最直接的定义与已知公式求解。",
    1: "换一条策略：用另一种等价变形重新求解（例如先求补事件的概率、或换用另一条公式），"
    "不要重复上一条路径。",
}


def run(state: Mapping[str, Any], ctx: NodeContext) -> Mapping[str, Any]:
    """取输入（`query` / `intent` / `recompute_attempt`）→ 检索 + 求解 → 落事件 → 返回更新。"""
    emit_node_start(ctx, label=LABEL)
    query = str(state.get("query") or "")
    intent = str(state.get("intent") or "")
    attempt = int(state.get("recompute_attempt") or 0)
    hint = str(state.get("strategy_hint") or STRATEGY_HINTS.get(attempt, ""))

    # ① 检索（**可缺环**：无命中/语料未就绪 ⇒ 如实降级，不编造出处）
    started = time.perf_counter()
    retrieval_call_id = emit_tool_call(ctx, "retrieval", args={"query": query})
    found = ctx.tools.call("retrieval", query=query, mode="adaptive")
    emit_tool_result(ctx, "retrieval", found, duration_ms=elapsed_ms(started), call_id=retrieval_call_id)
    hits = merge_pinned_hits(corpus_ref_ids(state), evidence_hits(found))

    # 概念 / 查公式类必须先有课程证据；题目求解允许只依据题目。
    if intent in ("explain", "lookup") and not hits:
        text = NO_COURSE_EVIDENCE
        ctx.events.emit("artifact", kind="explanation", payload={"body": text})
        emit_node_end(ctx, ok=bool(text), duration_ms=elapsed_ms(started), summary="未找到课程依据，已明确降级")
        update = {"solve": tool_update(("retrieval", found))}
        update.update(
            {
                "steps": [],
                "artifact_kind": "explanation",
                "answer_text": text,
                "final_answer": text,
                "answer": "",
                "expression": "",
                "cite_id": None,
                "cite_ids": [],
            }
        )
        return update

    # ② 求解（唯一出网口；端点与凭据由 `NodeContext` 带进来）
    started = time.perf_counter()
    llm_call_id = emit_tool_call(ctx, "llm", args=endpoint_label(ctx))
    answer = ctx.call_model(
        (
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": f"{hint}\n{evidence_prompt(hits)}\n{prompt_query(state)}"},
        )
    )
    elapsed = elapsed_ms(started)
    emit_tool_result(ctx, "llm", answer, duration_ms=elapsed, call_id=llm_call_id)

    if not answer.ok:
        emit_node_end(ctx, ok=False, duration_ms=elapsed, summary=f"求解失败（{answer.reason}）")
        update: "dict[str, Any]" = {"solve": tool_update(("retrieval", found), ("llm", answer))}
        return update

    text = str((answer.value or {}).get("text") or "") if isinstance(answer.value, Mapping) else ""
    parsed = parse_solution(text)
    steps = parsed["steps"] if parsed else []
    citations = validate_citations((parsed or {}).get("citations"), hits)
    cited = [item["cite_id"] for item in citations]
    cite_ids = cited or validate_cite_ids((parsed or {}).get("cite_ids"), hits)
    if intent in ("explain", "lookup") and hits and not cite_ids:
        text = CITATION_REJECTED
        parsed = None
        steps = []
    if parsed and parsed.get("decomposition"):
        ctx.events.emit("artifact", kind="decomposition", payload=parsed["decomposition"])

    if cite_ids:
        ctx.events.emit(
            "artifact",
            kind="cite",
            payload={"items": citations or [{"cite_id": cite_id, "quote": quote_for(cite_id, hits)} for cite_id in cite_ids]},
        )

    if intent == "solve" and len(steps) >= MIN_STEPS:
        kind = "solution"
        ctx.events.emit(
            "artifact",
            kind=kind,
            payload={"title": parsed["title"], "steps": steps, "cite_id": cite_ids[0] if cite_ids else None},
        )
        summary = f"已出解答（{len(steps)} 步 · 出处 {', '.join(cite_ids) if cite_ids else '无'}）"
    else:
        kind = "explanation"
        ctx.events.emit("artifact", kind=kind, payload={"body": text[:BODY_MAX]})
        if intent == "solve":
            summary = f"模型没给出可用的 ≥{MIN_STEPS} 步过程 ⇒ 按讲解输出（不发 solution）"
        else:
            summary = f"按 {intent} 输出讲解"

    # ★ `ok` 派生自"真的产出了可展示的内容"（R-Q ②：不写字面量）
    emit_node_end(ctx, ok=bool(text), duration_ms=elapsed, summary=summary)
    update = {"solve": tool_update(("retrieval", found), ("llm", answer))}
    update.update(
        {
            "steps": steps,  # ★ 与解答事件的 payload.steps **同一个对象**（F2 两处逐值一致）
            "artifact_kind": kind,
            "answer_text": text[:BODY_MAX],  # 原始回答：验证与降级仍可读取
            "final_answer": concise_final_answer(parsed, text),
            "answer": (parsed or {}).get("answer", ""),
            "expression": (parsed or {}).get("expression", ""),
            "cite_id": cite_ids[0] if cite_ids else None,
            "cite_ids": cite_ids,
        }
    )
    return update


def concise_final_answer(parsed: "Mapping[str, Any] | None", raw_text: str) -> str:
    """从模型结构化输出中取面向用户的最终答案；绝不把内部协议 JSON 原样上屏。"""
    if parsed:
        answer = str(parsed.get("answer") or "").strip()
        if answer:
            return answer[:BODY_MAX]
        steps = parsed.get("steps")
        if isinstance(steps, list):
            parts = [
                str(step.get("explanation") or "").strip()
                for step in steps
                if isinstance(step, Mapping)
            ]
            summary = "；".join(part for part in parts if part).strip()
            if summary:
                return summary[:BODY_MAX]
        return "本次未生成简洁最终答案，请查看结构化步骤。"
    text = raw_text.strip()
    if text.startswith("{") and text.endswith("}"):
        return "本次未生成简洁最终答案，请查看结构化步骤。"
    return text[:BODY_MAX] or "本次未生成可展示的最终答案。"


def first_cite(result: Any) -> "str | None":
    """从检索命中里取第一条 `cite_id`；**没有命中就返回 `None`**（不得编造，F10 · N2）。"""
    value = getattr(result, "value", None)
    if not getattr(result, "ok", False) or not isinstance(value, Mapping):
        return None
    hits = value.get("hits")
    if not isinstance(hits, list) or not hits:
        return None
    first = hits[0]
    if isinstance(first, Mapping):
        cite = first.get("cite_id")
        if isinstance(cite, str) and cite:
            return cite
    return None


def evidence_hits(result: Any) -> "list[dict[str, Any]]":
    """取本轮真实命中的证据对象；失败或空命中返回空列表。"""
    value = getattr(result, "value", None)
    if not getattr(result, "ok", False) or not isinstance(value, Mapping):
        return []
    hits = value.get("hits")
    if not isinstance(hits, list):
        return []
    return [dict(hit) for hit in hits[:EVIDENCE_LIMIT] if isinstance(hit, Mapping)]


def corpus_ref_ids(state: Mapping[str, Any]) -> "list[str]":
    """取当前请求中选择的课程证据 cite_id，保持请求顺序并去重。"""
    context = state.get("context")
    if not isinstance(context, Mapping):
        return []
    refs = context.get("refs")
    if not isinstance(refs, list):
        return []
    ids: "list[str]" = []
    for ref in refs:
        if not isinstance(ref, Mapping) or ref.get("kind") != "corpus":
            continue
        cite_id = str(ref.get("id") or "")
        if cite_id and cite_id not in ids:
            ids.append(cite_id)
    return ids


def merge_pinned_hits(
    cite_ids: "list[str]", retrieved: "list[dict[str, Any]]"
) -> "list[dict[str, Any]]":
    """把用户选中的课程证据放在检索命中前部，再补普通检索并去重。"""
    merged: "list[dict[str, Any]]" = []
    seen: "set[str]" = set()
    for hit in [*rag_search.selected(cite_ids), *retrieved]:
        cite_id = str(hit.get("cite_id") or "")
        if cite_id and cite_id not in seen:
            seen.add(cite_id)
            merged.append(hit)
        if len(merged) >= EVIDENCE_LIMIT:
            break
    return merged


def evidence_prompt(hits: "list[dict[str, Any]]") -> str:
    """把命中正文（不只 120 字摘要）装成模型可用的证据包。"""
    if not hits:
        return "课程证据：无。不得声称回答有课程依据。"
    parts = ["课程证据（引用时必须使用下列 cite_id）："]
    for hit in hits:
        content = str(hit.get("content") or hit.get("snippet") or "").strip()[:EVIDENCE_EXCERPT_MAX]
        parts.append(
            f"[{hit.get('cite_id')}] {hit.get('title', '')} / {hit.get('section', '')}\n{content}"
        )
    return "\n\n".join(parts)


def validate_cite_ids(raw: Any, hits: "list[dict[str, Any]]") -> "list[str]":
    """只保留本轮证据中真实存在、顺序稳定且不重复的 cite_id。"""
    allowed = {str(hit.get("cite_id")) for hit in hits if hit.get("cite_id")}
    if not isinstance(raw, list):
        return []
    valid: "list[str]" = []
    for item in raw:
        cite_id = str(item)
        if cite_id in allowed and cite_id not in valid:
            valid.append(cite_id)
    return valid


def validate_citations(raw: Any, hits: "list[dict[str, Any]]") -> "list[dict[str, str]]":
    """校验模型引用：cite_id 必须来自本轮证据，quote 必须逐字出现在该证据正文。"""
    if not isinstance(raw, list):
        return []
    by_id = {str(hit.get("cite_id")): str(hit.get("content") or "") for hit in hits}
    valid: "list[dict[str, str]]" = []
    seen: "set[tuple[str, str]]" = set()
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        cite_id = str(item.get("cite_id") or "")
        quote = " ".join(str(item.get("quote") or "").split()).strip()[:300]
        content = " ".join(by_id.get(cite_id, "").split())
        key = (cite_id, quote)
        if not cite_id or not quote or cite_id not in by_id or quote not in content or key in seen:
            continue
        seen.add(key)
        valid.append({"cite_id": cite_id, "quote": quote})
    return valid


def quote_for(cite_id: str, hits: "list[dict[str, Any]]") -> str:
    """引用片段优先用摘要，限制在契约 quote 的 300 字上界。"""
    for hit in hits:
        if str(hit.get("cite_id")) == cite_id:
            return str(hit.get("snippet") or hit.get("content") or "")[:300]
    return ""


def parse_solution(text: str) -> "dict[str, Any] | None":
    """把模型回答解析成 ``{title, steps, answer, expression}``；**解析不了就返回 `None`**。

    ★ 返回 `None` 不是错误 —— 它意味着"模型没按约定给结构"，由调用方**如实降级**（见模块头）。
    每步两个字段都必须非空（F2），否则整份作废（**不用空步骤凑数**）。
    """
    payload = _extract_object(text)
    if payload is None:
        return None
    raw_steps = payload.get("steps")
    if not isinstance(raw_steps, list):
        return None
    steps: "list[dict[str, str]]" = []
    for item in raw_steps:
        if not isinstance(item, Mapping):
            return None
        explanation = str(item.get("explanation") or "").strip()
        formula = str(item.get("formula") or "").strip()
        if not explanation or not formula:
            return None
        steps.append(
            {"explanation": explanation[:STEP_FIELD_MAX], "formula": formula[:STEP_FIELD_MAX]}
        )
    return {
        "title": str(payload.get("title") or "").strip()[:TITLE_MAX] or None,
        "steps": steps,
        "answer": str(payload.get("answer") or "").strip()[:EXPRESSION_MAX],
        "expression": str(payload.get("expression") or "").strip()[:EXPRESSION_MAX],
        "cite_ids": [str(item) for item in payload.get("cite_ids", [])][:20]
        if isinstance(payload.get("cite_ids"), list) else [],
        "citations": [
            {"cite_id": str(item.get("cite_id") or ""), "quote": str(item.get("quote") or "")}
            for item in payload.get("citations", [])
            if isinstance(item, Mapping)
        ][:20] if isinstance(payload.get("citations"), list) else [],
        "decomposition": parse_decomposition(payload.get("decomposition")),
    }


def parse_decomposition(raw: Any) -> "dict[str, Any] | None":
    """校验 F17 拆解（`hint.schema.json#/definitions/decomposition`）。

    ★ `model_id` **必须命中 `content/types.json`**；模型编造一个不存在的 ID
      ⇒ 置 `null` 并写明原因（F17："未匹配模型"必须显式，不得装懂）。
    """
    if not isinstance(raw, Mapping):
        return None
    known = str(raw.get("known") or "").strip()[:1000]
    asked = str(raw.get("asked") or "").strip()[:1000]
    if not known or not asked:
        return None
    proposed = raw.get("model_id")
    model_id = proposed if isinstance(proposed, str) and proposed in _type_ids() else None
    note = str(raw.get("note") or "").strip()[:300]
    if proposed and model_id is None:
        note = (note or "模型给出的题型 ID 不在资产内")[:300]
    body: "dict[str, Any]" = {"known": known, "asked": asked, "model_id": model_id}
    if note:
        body["note"] = note
    return body


def _type_ids() -> "frozenset[str]":
    """题型 ID 集合（惰性读一次资产；资产缺失时返回空集 ⇒ 一律 `model_id=null`）。"""
    global _TYPE_IDS
    if _TYPE_IDS is None:
        try:
            data = json.loads(_TYPES_PATH.read_text(encoding="utf-8"))
            items = data.get("items") if isinstance(data, dict) else None
            _TYPE_IDS = frozenset(
                str(item["pt_id"])
                for item in items or []
                if isinstance(item, Mapping) and isinstance(item.get("pt_id"), str)
            )
        except (OSError, json.JSONDecodeError):
            _TYPE_IDS = frozenset()
    return _TYPE_IDS


def _extract_object(text: str) -> "dict[str, Any] | None":
    """从（可能带 ``` 围栏或前后废话的）回答里取出第一个 JSON 对象。"""
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


__all__ = [
    "LABEL",
    "MIN_STEPS",
    "NO_COURSE_EVIDENCE",
    "STRATEGY_HINTS",
    "concise_final_answer",
    "corpus_ref_ids",
    "evidence_hits",
    "evidence_prompt",
    "first_cite",
    "merge_pinned_hits",
    "parse_decomposition",
    "parse_solution",
    "quote_for",
    "run",
    "validate_cite_ids",
    "validate_citations",
]
