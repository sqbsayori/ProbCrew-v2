"""B6.5 受控自主规划：意图候选、能力卡、计划校验与观察投影。"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Literal, Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.learning import catalog
from app.rag import concept_map
from app.tools.agent import AgentToolRegistry, canonical_char_count

INTENTS = (
    "greeting",
    "course_question",
    "learning_status",
    "learning_plan",
    "case",
    "visualization",
    "checkpoint",
    "unrelated",
    "conversation",
    "clarification",
)
ACTIONABLE_INTENTS = frozenset({
    "course_question", "learning_status", "learning_plan", "case", "visualization", "checkpoint",
})
MAX_INTENTS = 3
MAX_PLAN_TOOLS = 3
MAX_OBSERVATION_CHARS = 3000

TOOL_LABELS = {
    "search_course_evidence": "检索课程证据",
    "get_course_map": "读取课程地图",
    "get_course_context": "读取知识点上下文",
    "get_learning_snapshot": "读取学情快照",
    "query_case_catalog": "查询案例目录",
    "get_case": "读取案例",
    "query_visualization_catalog": "查询可视化资源",
}

INTENT_LABELS = {
    "greeting": "回应问候",
    "course_question": "检索课程依据",
    "learning_status": "读取学情",
    "learning_plan": "制定学习计划",
    "case": "查询案例",
    "visualization": "查询可视化资源",
    "checkpoint": "准备理解检查",
    "unrelated": "说明能力边界",
    "conversation": "回应对话",
    "clarification": "确认问题范围",
}

CANDIDATE_TOOLS: Mapping[str, tuple[str, ...]] = {
    "course_question": ("search_course_evidence", "get_course_context", "get_course_map"),
    "learning_status": ("get_learning_snapshot",),
    "learning_plan": (
        "get_learning_snapshot", "get_course_map", "get_course_context", "search_course_evidence",
    ),
    "case": ("query_case_catalog", "get_case", "search_course_evidence"),
    "visualization": ("query_visualization_catalog", "get_course_context", "search_course_evidence"),
    "checkpoint": ("get_learning_snapshot", "get_course_context", "search_course_evidence"),
    "clarification": (),
    "greeting": (),
    "unrelated": (),
    "conversation": (),
}

TOOL_CAPABILITY_CARDS: Mapping[str, Mapping[str, str]] = {
    "search_course_evidence": {
        "purpose": "检索教材原文与可核对证据",
        "use_when": "需要解释概念、公式、定理或回答课程事实",
        "required": "query；可选 k=1..5、kc_ids",
        "avoid": "不要用于查询个人资产目录",
    },
    "get_course_map": {
        "purpose": "读取章节目录和知识点覆盖结构",
        "use_when": "需要总览、章节范围或学习计划结构",
        "required": "scope=all|current；current 需要 current_kc_id",
        "avoid": "不要用它代替具体课程证据",
    },
    "get_course_context": {
        "purpose": "读取知识点、前置后继与公式",
        "use_when": "已有明确 kc_id，需要结构或先修关系",
        "required": "kc_id",
        "avoid": "kc_id 不明确时先澄清或检索",
    },
    "get_learning_snapshot": {
        "purpose": "读取当前用户的掌握度、错题和学情摘要",
        "use_when": "询问薄弱点、进度、错题或学习计划",
        "required": "scope；可选 kc_ids、include、limit",
        "avoid": "不要在课程事实问题上代替教材证据",
    },
    "query_case_catalog": {
        "purpose": "查询教师案例摘要",
        "use_when": "用户需要案例列表或案例主题",
        "required": "scope=teacher|auto|personal",
        "avoid": "目录没有返回 case_id 时不得编造",
    },
    "get_case": {
        "purpose": "读取一个已知 case_id 的案例摘要和步骤",
        "use_when": "目录唯一命中且用户要求打开详情",
        "required": "case_id",
        "avoid": "不得使用未由目录返回的 case_id",
    },
    "query_visualization_catalog": {
        "purpose": "查询标准或个人可视化资源",
        "use_when": "用户需要分布图、交互可视化或个人资产；根据错题推荐时使用薄弱知识点",
        "required": "scope=auto|standard|mine；可选 query、distribution、kc_id、asset_id",
        "avoid": "目录没有返回 asset_id 时不得编造；empty 时可参考 available_standard_kcs 选择已有覆盖的薄弱知识点重查",
    },
}

PLANNER_SYSTEM_PROMPT = (
    "你是概率论学习助手的受控工具规划器。只输出一个 JSON 对象，不要 Markdown，不要解释。"
    "格式：{\"intent\":\"主意图\",\"secondary_intents\":[],\"action\":\"call_tools|clarify|finalize\","
    "\"tool_calls\":[{\"name\":\"工具名\",\"arguments\":{}}],"
    "\"clarification_question\":\"可选问题\",\"reason_code\":\"短代码\"}。"
    "intent 只能取 10 个枚举之一：greeting、course_question、learning_status、learning_plan、case、visualization、checkpoint、unrelated、conversation、clarification。"
    "只能从 allowed_tools 中选工具；默认最多 2 个工具调用，确有必要最多 3 个；不得编造 ID。"
    "动作 call_tools 时必须给出工具；clarify 时必须给出一个具体问题；finalize 时不得调用工具，"
    "且 actionable 意图（course_question/learning_status/learning_plan/case/visualization/checkpoint）在必需工具未完成时不得 finalize。"
    "高歧义才澄清；能安全组合多个任务时再组合；不要为了展示工具而调用。不要输出隐藏推理。"
    "若消息用口语描述课程概念（如“反推的公式”“画图的东西”“筛查的例子”），优先把候选词改写成规范术语后调用检索/目录工具验证，不要直接澄清；只有完全无法判断主题时才 clarify。"
    "若入参含 signals：仅当 signals.proactive_budget=allowed 时最多主动推荐 1 个资源（案例优先→可视化），不得重复 signals.last_suggested；"
    "需要判断掌握/错题时可调用 1 次 get_learning_snapshot（kc_ids=focus_kcs, limit=3），否则不要额外调用。"
    "若入参含 replan：表示上一轮工具没有拿到可用证据，请改写检索词或改选工具补证；"
    "若 observations 已有 get_learning_snapshot，推荐案例或可视化时应优先使用其中的错题 kc_ids 或知识点名称作为查询参数，不要继续拿原句检索；"
    "若可视化结果为空，应结合 observations 中的 available_standard_kcs 重新选择参数（scope=standard、匹配的 kc_id 或规范名称），不要重复原参数；"
    "仍无法确定具体知识点时用 clarify 提一个具体问题，不要重复完全相同的工具调用。"
)

PROBABILITY_HINTS = ("概率", "贝叶斯", "条件", "分布", "随机", "样本", "检验", "期望", "方差")
GENERIC_COURSE_TERMS = ("公式", "定理", "定义", "区别", "为什么", "怎么算", "如何计算")
COURSE_EXPLANATION_TERMS = (
    "解释", "区别", "为什么", "怎么算", "如何计算", "定义", "含义", "解决什么", "推导", "证明", "证据",
    # 仅收“明确指向概念混淆”的短语；"不懂/老混"可能只是案例/进度请求的铺垫，不在此硬判为课程问题。
    "分不清", "搞混", "不理解", "听不明白", "没看懂",
)

#: 概念性错误线索：与具体概率术语、learning_status 同时出现时，
#: 说明不仅查看学情，还需要解释概念本身（不把“不懂”等泛化词硬判为课程问题）。
CONCEPT_DIAGNOSIS_TERMS = (
    "漏掉", "漏了", "漏写", "老是漏", "总是漏", "老漏", "总漏",
    "老是错", "总是错", "老是做错", "总是做错", "老做错", "总做错",
    "记反", "用反", "反着来", "算错", "做错",
)

#: 对话信号里判定“困惑”的词典（确定性规则，零模型调用）。
CONFUSION_TERMS = (
    "还是不懂", "又错", "老是搞混", "搞混", "老混", "为什么总错", "总是错", "总错", "分不清",
    "不理解", "听不懂", "听不明白", "没看懂", "不会做", "老错", "又错了", "懵", "混了",
)
PROACTIVE_COOLDOWN_TURNS = 3

#: 每个 actionable 意图“必需完成”的工具；供 validate_decision 拒绝无工具 finalize。
INTENT_REQUIRED_TOOLS: "Mapping[str, tuple[str, ...]]" = {
    "course_question": ("search_course_evidence",),
    "checkpoint": ("search_course_evidence",),
    "learning_status": ("get_learning_snapshot",),
    "learning_plan": ("get_learning_snapshot", "search_course_evidence"),
    "case": ("query_case_catalog",),
    "visualization": ("query_visualization_catalog",),
}


@dataclass(frozen=True)
class IntentCandidate:
    intent: str
    confidence: Literal["high", "medium", "low"]
    position: int


class PlannerToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class PlannerDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: str = Field(min_length=1, max_length=64)
    secondary_intents: "list[str]" = Field(default_factory=list, max_length=MAX_INTENTS - 1)
    action: Literal["call_tools", "clarify", "finalize"]
    tool_calls: "list[PlannerToolCall]" = Field(default_factory=list, max_length=MAX_PLAN_TOOLS)
    clarification_question: "str | None" = Field(default=None, max_length=300)
    reason_code: str = Field(default="agent_plan", max_length=64)


def _first_position(message: str, terms: Sequence[str]) -> "int | None":
    positions = [message.find(term) for term in terms if term and term in message]
    return min(positions) if positions else None


def _knowledge_candidates(message: str) -> "list[tuple[str, int]]":
    result = []
    for node in catalog.knowledge_tree().get("nodes") or []:
        name = str(node.get("name") or "").strip()
        if name and name in message:
            result.append((name, message.find(name)))
    return result


def detect_intent_candidates(message: str, page_context: Mapping[str, Any]) -> "list[IntentCandidate]":
    """分别识别可组合意图；按消息中最先明确出现的任务排序。"""
    text = str(message or "").strip()
    found: "dict[str, tuple[str, int]]" = {}

    def add(intent: str, position: "int | None", confidence: Literal["high", "medium", "low"] = "high") -> None:
        if position is None:
            return
        current = found.get(intent)
        rank = {"high": 3, "medium": 2, "low": 1}
        if current is None or rank[confidence] > rank[current[0]] or position < current[1]:
            found[intent] = (confidence, position)

    lowered = text.lower()
    if lowered in {"你好", "您好", "hello", "hi", "嗨", "哈喽", "在吗", "早上好", "晚上好", "下午好", "早安", "晚安"}:
        add("greeting", 0)
    conversation_terms = (
        "好的", "好呀", "嗯", "谢谢", "继续", "再说一遍", "再讲一遍", "再通俗", "再简单",
        "明白了吗", "懂了吗", "这个呢", "那个呢", "随便聊聊", "今天", "累了", "可以吗",
        # 身份 / 能力 / 告别：确定性快道 → 直接成文，不进规划模型
        "你是谁", "介绍一下你自己", "介绍一下你", "你叫什么", "你能做什么", "你会做什么",
        "你会什么", "你有什么功能", "怎么用你", "你可以帮我做什么", "你能帮我什么",
        "再见", "拜拜", "bye", "goodbye", "下次见", "回头见", "辛苦了",
    )
    if any(term in text for term in conversation_terms):
        add("conversation", _first_position(text, conversation_terms), "medium")
    add("case", _first_position(text, ("案例", "实例", "情境题", "例子", "筛查", "病患", "那个题")))
    add("visualization", _first_position(text, (
        "可视化", "分布图", "图表", "动态图", "曲线图", "曲线", "长啥样", "画图", "弄张图",
        "给个图", "整个图", "来张图", "的图", "个图", "张图", "有没有图", "图能看",
    )))
    add("checkpoint", _first_position(text, (
        "检查", "测验", "测试题", "测试", "练习", "测我", "小测", "考考我", "例题",
        "能练", "练一下", "练练", "刷题", "做点题",
    )))
    add("learning_plan", _first_position(text, (
        "复习", "计划", "两周", "安排", "目标", "学习路径", "学到哪", "章节", "课程地图",
        "知识结构", "课程结构", "地图",
    )))
    add("learning_status", _first_position(text, (
        "薄弱", "缺什么", "掌握", "进度", "错题", "学情", "丢分", "哪不行", "错哪", "算错",
        "做错", "又错", "离及格", "问题在哪", "哪有问题", "掌握得咋样",
    )))

    knowledge = _knowledge_candidates(text)
    strong_positions = [text.find(term) for term in PROBABILITY_HINTS if term in text]
    strong_positions.extend(item[1] for item in knowledge)
    strong_course_position = min(strong_positions) if strong_positions else None
    generic_course_position = _first_position(text, GENERIC_COURSE_TERMS)
    explicit_course_position = _first_position(text, COURSE_EXPLANATION_TERMS)
    concept_diagnosis_position = _first_position(text, CONCEPT_DIAGNOSIS_TERMS)
    other_explanatory_intent = "visualization" in found or "case" in found or "learning_status" in found or "checkpoint" in found
    if other_explanatory_intent:
        if explicit_course_position is not None:
            add("course_question", explicit_course_position, "high")
        elif "learning_plan" in found and strong_course_position is not None:
            add("course_question", strong_course_position, "high")
        elif (
            "learning_status" in found
            and strong_course_position is not None
            and concept_diagnosis_position is not None
        ):
            # 概念性错误 + 学情诊断：保留 learning_status 为主任务，概念解释作为次级意图。
            add("course_question", found["learning_status"][1] + 1, "high")
    elif generic_course_position is not None:
        add("course_question", generic_course_position, "high" if strong_course_position is not None else "medium")
    elif strong_course_position is not None:
        add("course_question", strong_course_position, "high")

    if not found and isinstance(page_context.get("kc_id"), str) and any(term in text for term in ("这个", "它", "这里", "刚才")):
        add("course_question", 0, "medium")

    actionable = sorted(
        ((intent, data) for intent, data in found.items() if intent in ACTIONABLE_INTENTS),
        key=lambda item: item[1][1],
    )[:MAX_INTENTS]
    if actionable:
        return [IntentCandidate(intent, data[0], data[1]) for intent, data in actionable]
    if "conversation" in found:
        return [IntentCandidate("conversation", found["conversation"][0], found["conversation"][1])]
    if "greeting" in found:
        return [IntentCandidate("greeting", found["greeting"][0], found["greeting"][1])]
    return [IntentCandidate("clarification", "low", 0)]


def requires_model_planner(candidates: Sequence[IntentCandidate], planner_mode: str) -> bool:
    if planner_mode == "strict" or not candidates:
        return False
    if candidates[0].intent in {"clarification", "unrelated"}:
        return True
    if candidates[0].intent == "conversation":
        return False
    if candidates[0].intent == "greeting":
        return False
    return any(candidate.confidence != "high" for candidate in candidates[:MAX_INTENTS])


def intent_names(candidates: Sequence[IntentCandidate]) -> "list[str]":
    return [candidate.intent for candidate in candidates[:MAX_INTENTS]]


def allowed_tool_names(
    planner_mode: str,
    candidates: Sequence[IntentCandidate],
    registry: AgentToolRegistry,
) -> "list[str]":
    available = set(registry.names())
    # guided / adaptive：模型道可用全部已注册只读工具（规则候选只作提示，不再做白名单门禁）。
    if planner_mode != "strict":
        return [name for name in registry.names() if name in available]
    # strict：确定性档，仅按规则候选意图取工具。
    allowed: "set[str]" = set()
    for candidate in candidates[:MAX_INTENTS]:
        allowed.update(CANDIDATE_TOOLS.get(candidate.intent, ()))
    return [name for name in registry.names() if name in allowed and name in available]


def infer_kc_id(message: str, page_context: Mapping[str, Any]) -> "str | None":
    current = page_context.get("kc_id")
    if isinstance(current, str) and current.startswith("kc_"):
        return current
    matches = []
    for node in catalog.knowledge_tree().get("nodes") or []:
        name = str(node.get("name") or "")
        if name and name in message:
            matches.append((len(name), str(node.get("kc_id") or "")))
    return max(matches)[1] if matches else None


def wants_case_detail(message: str) -> bool:
    return any(term in message for term in ("打开", "查看详情", "看看详情", "具体内容", "查看案例", "阅读案例"))


def deterministic_calls(
    intents: Sequence[str],
    message: str,
    page_context: Mapping[str, Any],
) -> "list[PlannerToolCall]":
    calls: "list[PlannerToolCall]" = []
    seen: "set[tuple[str, str]]" = set()
    kc_id = infer_kc_id(message, page_context)

    def add(name: str, arguments: Mapping[str, Any]) -> None:
        if len(calls) >= MAX_PLAN_TOOLS:
            return
        signature = (name, json.dumps(dict(arguments), ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        if signature in seen:
            return
        seen.add(signature)
        calls.append(PlannerToolCall(name=name, arguments=dict(arguments)))

    ordered = [intent for intent in intents if intent in ACTIONABLE_INTENTS]
    for intent in ordered:
        if intent in {"learning_status", "learning_plan"}:
            add("get_learning_snapshot", {"limit": 3})
        if intent == "learning_plan" and (
            not kc_id or any(term in message for term in ("总览", "章节", "课程地图", "学习路径"))
        ):
            add("get_course_map", {"scope": "current" if kc_id else "all", **({"current_kc_id": kc_id} if kc_id else {})})
        if intent in {"course_question", "learning_plan", "checkpoint"}:
            if kc_id:
                add("get_course_context", {"kc_id": kc_id, "max_items": 5})
            add("search_course_evidence", {"query": message, "k": 3, **({"kc_ids": [kc_id]} if kc_id else {})})
        if intent == "case":
            add("query_case_catalog", {"scope": "teacher", "query": message, "limit": 3})
        if intent == "visualization":
            add("query_visualization_catalog", {"scope": "auto", "query": message, "limit": 3})
    return calls


def direct_decision(candidates: Sequence[IntentCandidate], message: str, page_context: Mapping[str, Any]) -> PlannerDecision:
    names = intent_names(candidates)
    primary = names[0] if names else "clarification"
    calls = deterministic_calls(names, message, page_context)
    return PlannerDecision(
        intent=primary,
        secondary_intents=names[1:],
        action="call_tools" if calls else "finalize",
        tool_calls=calls,
        reason_code="high_confidence_rule" if calls else "direct_answer",
    )


def fallback_clarification(candidates: Sequence[IntentCandidate]) -> PlannerDecision:
    labels = "、".join(INTENT_LABELS.get(candidate.intent, candidate.intent) for candidate in candidates[:MAX_INTENTS])
    question = "请再具体说明你想先处理哪一项" + (f"：{labels}？" if labels else "课程问题？")
    return PlannerDecision(
        intent="clarification",
        action="clarify",
        clarification_question=question,
        reason_code="ambiguous_request",
    )


def compact_page_context(page_context: Mapping[str, Any]) -> "dict[str, Any]":
    return {
        key: page_context[key]
        for key in ("route", "kc_id", "problem_id", "view", "asset_id", "visualization_id", "selected_asset_id")
        if page_context.get(key) not in (None, "")
    }


def planner_messages(
    *,
    message: str,
    history: Sequence[Mapping[str, str]],
    page_context: Mapping[str, Any],
    candidates: Sequence[IntentCandidate],
    allowed_tools: Sequence[str],
    summary: "Mapping[str, Any] | None" = None,
    observation_context: Mapping[str, Any] | None = None,
    replan_context: Mapping[str, Any] | None = None,
    signals: Mapping[str, Any] | None = None,
) -> "list[dict[str, str]]":
    cards = [{"name": name, **dict(TOOL_CAPABILITY_CARDS[name])} for name in allowed_tools if name in TOOL_CAPABILITY_CARDS]
    payload = {
        "message": message,
        "history": [dict(item) for item in list(history)[-4:]],
        "page_context": compact_page_context(page_context),
        "intent_candidates": [
            {"intent": item.intent, "confidence": item.confidence}
            for item in candidates[:MAX_INTENTS]
        ],
        "allowed_tools": cards,
    }
    if summary:
        payload["session_summary"] = dict(summary)
    if observation_context:
        payload["observations"] = dict(observation_context)
    if replan_context:
        payload["replan"] = dict(replan_context)
    if signals:
        payload["signals"] = dict(signals)
    return [
        {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def planner_repair_messages(
    messages: Sequence[Mapping[str, str]],
    invalid_text: str,
    errors: Sequence[str],
) -> "list[dict[str, str]]":
    return [
        *[dict(item) for item in messages],
        {"role": "assistant", "content": str(invalid_text or "")[:4000]},
        {
            "role": "user",
            "content": json.dumps({
                "repair": True,
                "errors": [str(error)[:120] for error in errors[:8]],
                "instruction": "只返回修正后的单个 JSON 对象；不得增加候选外工具或编造 ID。",
            }, ensure_ascii=False),
        },
    ]


def validate_decision(
    decision: PlannerDecision,
    *,
    candidates: Sequence[IntentCandidate],
    allowed_tools: Sequence[str],
    registry: AgentToolRegistry,
    executed_calls: "Sequence[Mapping[str, Any]]" = (),
    completed_tools: "Sequence[str] | set[str] | None" = None,
    evidence_refs: "Sequence[str] | None" = None,
    required_intents: "Sequence[str]" = (),
) -> "list[str]":
    """校验规划决策的不变量。

    模型道放开工具后，不再要求 ``intent`` 必须来自规则候选（规则可能漏掉口语/隐含语义）；
    但必须守住：枚举合法、工具在注册表与白名单、参数过 schema、数量/去重、clarify 必带问题、
    actionable 意图未完成必需工具时不得 finalize、重规划不得重复已执行调用。
    """
    del candidates  # 候选只作为提示；保留参数以兼容现有调用方与测试。
    errors = []
    if decision.intent not in INTENTS:
        errors.append("intent_not_allowed")
    if len(set(decision.secondary_intents)) != len(decision.secondary_intents):
        errors.append("secondary_intents_duplicate")
    if any(item not in INTENTS for item in decision.secondary_intents):
        errors.append("secondary_intent_not_allowed")
    if decision.intent in decision.secondary_intents:
        errors.append("primary_intent_repeated")
    if decision.action == "call_tools" and (not decision.tool_calls or len(decision.tool_calls) > MAX_PLAN_TOOLS):
        errors.append("invalid_tool_call_count")
    if decision.action != "call_tools" and decision.tool_calls:
        errors.append("unexpected_tool_calls")
    if decision.action == "clarify" and not str(decision.clarification_question or "").strip():
        errors.append("clarification_question_missing")
    if decision.action != "clarify" and required_intents:
        present = {decision.intent, *decision.secondary_intents}
        if any(intent in ACTIONABLE_INTENTS and intent not in present for intent in required_intents):
            errors.append("dropped_pending_intent")
    if decision.action == "finalize" and decision.intent in ACTIONABLE_INTENTS:
        have = set(completed_tools or ())
        missing_tools = [name for name in INTENT_REQUIRED_TOOLS.get(decision.intent, ()) if name not in have]
        if "search_course_evidence" in INTENT_REQUIRED_TOOLS.get(decision.intent, ()) and evidence_refs is not None and not evidence_refs:
            missing_tools.append("evidence")
        if missing_tools:
            errors.append("finalize_without_tool_for_actionable_intent")
    executed: "set[str]" = set()
    for item in executed_calls or ():
        if isinstance(item, Mapping) and item.get("name") and isinstance(item.get("arguments") or {}, Mapping):
            executed.add(json.dumps(
                {"name": str(item.get("name")), "arguments": dict(item.get("arguments") or {})},
                ensure_ascii=False, sort_keys=True, separators=(",", ":"),
            ))
    signatures: "set[str]" = set()
    for call in decision.tool_calls:
        if call.name not in allowed_tools:
            errors.append("tool_not_found" if registry.get(call.name) is None else "tool_outside_candidates")
            continue
        spec = registry.get(call.name)
        if spec is None:
            errors.append("tool_not_found")
            continue
        try:
            spec.input_model.model_validate(call.arguments)
        except ValidationError:
            errors.append("invalid_tool_arguments")
        signature = json.dumps({"name": call.name, "arguments": call.arguments}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if signature in signatures:
            errors.append("duplicate_tool_call")
        if signature in executed:
            errors.append("duplicate_prior_tool_call")
        signatures.add(signature)
    return list(dict.fromkeys(errors))


def task_summary(intents: Sequence[str], calls: Sequence[PlannerToolCall], message: str) -> str:
    labels: "list[str]" = []
    for intent in intents[:MAX_INTENTS]:
        if intent == "case" and wants_case_detail(message) and any(call.name == "get_case" for call in calls):
            label = "查看案例详情"
        else:
            label = INTENT_LABELS.get(intent, intent)
        if label and label not in labels:
            labels.append(label)
    return "并".join(labels)[:160] or "处理当前问题"


def compact_observation_data(tool: str, data: Mapping[str, Any]) -> "dict[str, Any]":
    if tool == "search_course_evidence":
        return {
            "status": data.get("status"),
            "filtered": data.get("filtered"),
            "warnings": list(data.get("warnings") or [])[:4],
            "cite_ids": [item.get("cite_id") for item in list(data.get("hits") or [])[:3] if item.get("cite_id")],
            "truncated": data.get("truncated", False),
        }
    if tool == "get_course_map":
        return {
            "content_rev": data.get("content_rev"),
            "scope": data.get("scope"),
            "total_nodes": data.get("total_nodes"),
            "total_chapters": data.get("total_chapters"),
            "chapters": list(data.get("chapters") or [])[:8],
            "current_node": data.get("current_node"),
        }
    if tool == "get_course_context":
        return {
            "content_rev": data.get("content_rev"),
            "node": data.get("node"),
            "prerequisites": data.get("prerequisites"),
            "formulas": list(data.get("formulas") or [])[:3],
            "truncated": data.get("truncated", False),
        }
    if tool == "get_learning_snapshot":
        mastery = data.get("mastery") if isinstance(data.get("mastery"), Mapping) else {}
        wrong = data.get("wrong_questions") if isinstance(data.get("wrong_questions"), Mapping) else {}
        return {
            "status": data.get("status"),
            "total_attempts": data.get("total_attempts"),
            "mastery": {**dict(mastery), "topics": list(mastery.get("topics") or [])[:3]},
            "wrong_questions": {**dict(wrong), "items": list(wrong.get("items") or [])[:3]},
            "journey": data.get("journey"),
            "recent_summary": data.get("recent_summary"),
        }
    if tool == "query_case_catalog":
        return {
            "status": data.get("status"),
            "warnings": list(data.get("warnings") or [])[:4],
            "items": [
                {key: item.get(key) for key in ("case_id", "title", "summary", "difficulty", "kc_ids")}
                for item in list(data.get("items") or [])[:5]
            ],
            "truncated": data.get("truncated", False),
        }
    if tool == "get_case":
        return {
            key: data.get(key)
            for key in ("case_id", "title", "summary", "concept_ids", "step_titles", "source_status")
        }
    if tool == "query_visualization_catalog":
        compact = {
            "status": data.get("status"),
            "personal_status": data.get("personal_status"),
            "warnings": list(data.get("warnings") or [])[:4],
            "items": [
                {key: item.get(key) for key in ("asset_id", "source", "title", "kind", "distribution_ids", "kc_ids")}
                for item in list(data.get("items") or [])[:5]
            ],
            "truncated": data.get("truncated", False),
        }
        if data.get("available_standard_kcs"):
            compact["available_standard_kcs"] = list(data.get("available_standard_kcs") or [])[:30]
        return compact
    return dict(data)


def merge_observations(records: Sequence[Mapping[str, Any]], max_chars: int = MAX_OBSERVATION_CHARS) -> "dict[str, Any]":
    """合并工具观察并去重证据；返回值始终不超过模型上下文预算。"""
    entries: "list[dict[str, Any]]" = []
    evidence: "list[dict[str, Any]]" = []
    seen_cites: "set[str]" = set()
    truncated = False

    for record in records:
        tool = str(record.get("tool") or "")
        data = record.get("data") if isinstance(record.get("data"), Mapping) else {}
        if tool == "search_course_evidence":
            for item in data.get("hits") or []:
                cite_id = str(item.get("cite_id") or "")
                if not cite_id or cite_id in seen_cites:
                    continue
                seen_cites.add(cite_id)
                evidence.append({
                    "cite_id": cite_id,
                    "title": str(item.get("title") or "")[:80],
                    "quote": str(item.get("quote") or item.get("snippet") or "")[:200],
                    "page_start": item.get("page_start"),
                    "page_end": item.get("page_end"),
                })
        entry = {
            "tool": tool,
            "status": str(record.get("status") or "ok"),
            "summary": str(record.get("summary") or "")[:300],
            "data": compact_observation_data(tool, data),
        }
        entries.append(entry)

    result: "dict[str, Any]" = {"tools": [], "evidence": [], "truncated": False}
    for entry in entries:
        candidate = {**result, "tools": [*result["tools"], entry]}
        if canonical_char_count(candidate) > max_chars:
            entry = {**entry, "data": {"summary": entry["summary"], "truncated": True}, "truncated": True}
            candidate = {**result, "tools": [*result["tools"], entry]}
            truncated = True
        if canonical_char_count(candidate) <= max_chars:
            result = candidate
        else:
            truncated = True

    for item in evidence:
        candidate = {**result, "evidence": [*result["evidence"], item]}
        if canonical_char_count(candidate) > max_chars:
            truncated = True
            break
        result = candidate
    result["truncated"] = truncated
    return result


def completed_tool_names(tool_calls: Sequence[Mapping[str, Any]]) -> "set[str]":
    return {
        str(item.get("name") or "")
        for item in tool_calls
        if item.get("status") == "ok"
    }


def pending_intents(
    intents: Sequence[str],
    tool_calls: Sequence[Mapping[str, Any]],
    message: str,
    catalog_results: Sequence[Mapping[str, Any]],
    kc_id: "str | None" = None,
    *,
    evidence_refs: "Sequence[str] | None" = None,
) -> "list[str]":
    done = completed_tool_names(tool_calls)
    # 检索工具执行成功但零命中（evidence_refs 为空）不算完成：课程类意图需要真实证据才能收口，
    # 否则 observe 不会触发 replan，compose 写出的回答会被 verify 以“无课程证据”清空。
    # evidence_refs 未提供时（旧调用方）保持“只看工具状态”的兼容行为。
    search_executed = "search_course_evidence" in done
    search_ready = search_executed and (evidence_refs is None or bool(evidence_refs))
    pending = []
    for intent in intents[:MAX_INTENTS]:
        if intent == "learning_status" and "get_learning_snapshot" not in done:
            pending.append(intent)
        elif intent == "learning_plan" and (
            "get_learning_snapshot" not in done
            or not search_executed
            or (bool(kc_id) and "get_course_context" not in done)
        ):
            pending.append(intent)
        elif intent == "case":
            if "query_case_catalog" not in done:
                pending.append(intent)
            elif wants_case_detail(message) and "get_case" not in done and len(catalog_results) == 1:
                pending.append(intent)
        elif intent == "visualization":
            visual_calls = [
                item for item in tool_calls
                if item.get("name") == "query_visualization_catalog" and item.get("status") == "ok"
            ]
            visual_empty = bool(visual_calls) and all(
                isinstance(item.get("result_count"), int) and item.get("result_count") == 0
                for item in visual_calls
            )
            if "query_visualization_catalog" not in done or visual_empty:
                pending.append(intent)
        elif intent in {"course_question", "checkpoint"} and not search_ready:
            pending.append(intent)
    return pending


def continuation_calls(
    *,
    pending: Sequence[str],
    message: str,
    page_context: Mapping[str, Any],
    tool_calls: Sequence[Mapping[str, Any]],
    catalog_results: Sequence[Mapping[str, Any]],
) -> "list[PlannerToolCall]":
    if len(catalog_results) == 1 and wants_case_detail(message) and "get_case" not in completed_tool_names(tool_calls):
        case_id = str(catalog_results[0].get("case_id") or "")
        if case_id:
            return [PlannerToolCall(name="get_case", arguments={"case_id": case_id})]
    calls = deterministic_calls(pending, message, page_context)
    done_signatures = {
        (str(item.get("name") or ""), json.dumps(item.get("arguments") or {}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        for item in tool_calls
    }
    filtered = []
    for call in calls:
        signature = (call.name, json.dumps(call.arguments, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        if signature not in done_signatures:
            filtered.append(call)
    return filtered[:MAX_PLAN_TOOLS]


def _kc_match_terms(kc_id: str) -> "list[str]":
    terms: "list[str]" = []
    for node in catalog.knowledge_tree().get("nodes") or []:
        if str(node.get("kc_id") or "") == kc_id:
            name = str(node.get("name") or "").strip()
            if name and name not in terms:
                terms.append(name)
            break
    for alias in concept_map.CONCEPT_ALIASES.get(kc_id, ()):
        term = str(alias).strip()
        if len(term) >= 2 and term not in terms:
            terms.append(term)
    return terms


def conversation_signals(
    *,
    message: str,
    history: Sequence[Mapping[str, Any]],
    summary: Mapping[str, Any] | None,
    page_context: Mapping[str, Any] | None,
    cooldown_turns: int = PROACTIVE_COOLDOWN_TURNS,
) -> "dict[str, Any]":
    """确定性对话信号（零模型调用）：供模型道判断是否主动推荐/查学情。"""
    text = str(message or "")
    focus: "list[str]" = []

    def add_focus(kc: "str | None") -> None:
        if kc and kc.startswith("kc_") and kc not in focus:
            focus.append(kc)

    add_focus(infer_kc_id(text, page_context or {}))
    names = sorted(_knowledge_candidates(text), key=lambda item: item[1])
    if names:
        by_name = {
            str(node.get("name") or ""): str(node.get("kc_id") or "")
            for node in catalog.knowledge_tree().get("nodes") or []
        }
        for name, _pos in names:
            add_focus(by_name.get(name))
    focus = focus[:3]
    focus_terms = [term for kc in focus for term in _kc_match_terms(kc)]
    history_list = [item for item in (history or []) if isinstance(item, Mapping)]
    user_messages = [str(item.get("content") or "") for item in history_list if item.get("role") == "user"][-4:]
    repeat = sum(1 for content in user_messages if any(term in content for term in focus_terms)) if focus_terms else 0
    confusion = any(term in text for term in CONFUSION_TERMS)
    summary_map = summary if isinstance(summary, Mapping) else {}
    last_suggested = [
        str(item) for item in (summary_map.get("resource_ids") or [])
        if str(item).startswith(("case_", "vizstd_", "vizusr_"))
    ][:10]
    turn_index = len(history_list) // 2 + 1
    try:
        last_turn = int(summary_map.get("last_proactive_turn") or 0)
    except (TypeError, ValueError):
        last_turn = 0
    if not (repeat >= 2 or confusion):
        budget = "off"
    elif last_turn and turn_index - last_turn < cooldown_turns:
        budget = "cooldown"
    else:
        budget = "allowed"
    return {
        "focus_kcs": focus,
        "repeat_same_kc_4turns": repeat,
        "confusion": confusion,
        "last_suggested": last_suggested,
        "proactive_budget": budget,
    }


__all__ = [
    "ACTIONABLE_INTENTS",
    "CANDIDATE_TOOLS",
    "MAX_OBSERVATION_CHARS",
    "MAX_PLAN_TOOLS",
    "IntentCandidate",
    "PlannerDecision",
    "PlannerToolCall",
    "allowed_tool_names",
    "compact_page_context",
    "CONFUSION_TERMS",
    "INTENT_REQUIRED_TOOLS",
    "completed_tool_names",
    "continuation_calls",
    "conversation_signals",
    "detect_intent_candidates",
    "deterministic_calls",
    "direct_decision",
    "fallback_clarification",
    "intent_names",
    "merge_observations",
    "pending_intents",
    "planner_messages",
    "planner_repair_messages",
    "requires_model_planner",
    "task_summary",
    "validate_decision",
    "wants_case_detail",
]