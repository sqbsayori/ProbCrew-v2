"""学习助手的规则提示、对话信号与工具观察投影。

规则只提供意图提示和确定性兜底素材，不再控制模型工具权限或任务完成状态。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Mapping, Sequence

from app.learning import catalog
from app.rag import concept_map
from app.tools.agent import canonical_char_count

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

CONFUSION_TERMS = (
    "还是不懂", "又错", "老是搞混", "搞混", "老混", "为什么总错", "总是错", "总错", "分不清",
    "不理解", "听不懂", "听不明白", "没看懂", "不会做", "老错", "又错了", "懵", "混了",
)
PROACTIVE_COOLDOWN_TURNS = 3


@dataclass(frozen=True)
class IntentCandidate:
    intent: str
    confidence: Literal["high", "medium", "low"]
    position: int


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
    """规则只产出意图提示；不再决定工具白名单或最终规划结果。"""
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


def intent_names(candidates: Sequence[IntentCandidate]) -> "list[str]":
    return [candidate.intent for candidate in candidates[:MAX_INTENTS]]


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


def compact_page_context(page_context: Mapping[str, Any]) -> "dict[str, Any]":
    return {
        key: page_context[key]
        for key in ("route", "kc_id", "problem_id", "view", "asset_id", "visualization_id", "selected_asset_id")
        if page_context.get(key) not in (None, "")
    }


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
        weak_kcs: "list[str]" = []
        for item in list(wrong.get("items") or [])[:3]:
            if isinstance(item, Mapping):
                for kc in item.get("kc_ids") or []:
                    if kc and str(kc) not in weak_kcs:
                        weak_kcs.append(str(kc))
        for item in list(mastery.get("topics") or [])[:3]:
            if isinstance(item, Mapping) and item.get("topic") and str(item["topic"]) not in weak_kcs:
                weak_kcs.append(str(item["topic"]))
        return {
            "status": data.get("status"),
            "total_attempts": data.get("total_attempts"),
            "mastery": {**dict(mastery), "topics": list(mastery.get("topics") or [])[:3]},
            "wrong_questions": {**dict(wrong), "items": list(wrong.get("items") or [])[:3]},
            "weak_kc_ids": weak_kcs[:10],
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
    "CONCEPT_DIAGNOSIS_TERMS",
    "CONFUSION_TERMS",
    "COURSE_EXPLANATION_TERMS",
    "GENERIC_COURSE_TERMS",
    "INTENTS",
    "INTENT_LABELS",
    "IntentCandidate",
    "MAX_INTENTS",
    "MAX_OBSERVATION_CHARS",
    "MAX_PLAN_TOOLS",
    "PROACTIVE_COOLDOWN_TURNS",
    "PROBABILITY_HINTS",
    "TOOL_CAPABILITY_CARDS",
    "TOOL_LABELS",
    "compact_observation_data",
    "compact_page_context",
    "conversation_signals",
    "detect_intent_candidates",
    "infer_kc_id",
    "intent_names",
    "merge_observations",
    "wants_case_detail",
]
