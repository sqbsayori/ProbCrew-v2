"""本地语料检索工具 —— W4 · T1（``docs/06 §11`` 的 W4 行 · F10 的检索侧）。

D1 主路径是 BM25 + 中文 bigram；D2 增加可选的 dense/hybrid/adaptive 实验通道。运行期默认仍以
BM25 为主，只有 BM25 无结果时才由 dense 兜底。检索不承诺任何语料外的答案：没有可信命中就必须
返回 ``cite_unavailable``。

形状（计划 §4.7① 写死）：

- ``ENTRY = search(query, *, corpus_dir="", limit=5)`` —— **签名不变**（``graph/registry.py`` 声明它、
  ``graph/nodes/solve.py`` 调它，``solve.first_cite`` 读 ``value["hits"][0]["cite_id"]``）；
- ``corpus_dir=""`` ⇒ 默认 ``<repo>/backend/data/corpus``，**由 ``__file__`` 推导**（不依赖 cwd，
  换机器 / 换工作目录都取同一个目录）；
- 返回 ``value = {"hits": [{"cite_id", "title", "chapter", "snippet"}]}``；``snippet`` 取自**正文**
  （不含 front matter）；
- ★ **降级只有一条码**：目录缺失 / 目录内无可用语料（缺必填字段、或 ``license`` 不在白名单）/
  无命中 ⇒ ``ok=False, reason="cite_unavailable"`` —— 如实说"出处暂不可用"，**不得凭记忆编造章节号**
  （F10 · N2）。三类的差异写进**审计日志**（``core.logging.log_action``，R-O：只记 ID 与动作），
  **不新增 ``value`` 字段**（``tool.result.data`` 的契约不变）。
- 入参：``query`` 非字符串或 strip 后为空 ⇒ ``ok=False, reason="parse_error"``（"未执行，不是不通过"，
  与 ``tools/expression.py`` 同口径）；``limit`` 夹在 1–20（越界夹取，不报错）。

**索引确定性**（同一份语料每次同一顺序）：只扫 ``corpus/**/*.md``；中文按 **2-gram**、英文/数字按
**小写词**切分；BM25 ``k1=1.2`` / ``b=0.75``；得分并列时按 ``cite_id`` **字典序升序**。

**不出网**：本文件不得 import ``urllib`` / ``socket`` / ``http``（R-K；机器可执行面在
``backend/tests/test_tools.py`` 的 AST 断言）。语料由 ``scripts/fetch_corpus.py`` **离线预抓**，
运行期只读缓存（``docs/02 §1.3``："预抓 + 运行期只读"）。

★ front matter 用**最小子集**自己解析（``key: value`` 单行标量）：``requirements.txt`` 不含 PyYAML，
而写入方是我们自己的 ``scripts/fetch_corpus.py`` ⇒ 形状可控、不引依赖。
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Sequence

from app.core.config import load_settings
from app.core.logging import log_action
from app.tools import CITE_UNAVAILABLE, PARSE_ERROR, ToolResult
from app.tools.embedding import (
    MODEL_ID as EMBEDDING_MODEL,
    PROVIDERS as EMBEDDING_PROVIDERS,
    embedding_model_id,
    embed_texts,
)

#: 默认语料根 —— ``<repo>/backend/data/corpus``（``__file__`` 推导，不依赖 cwd）。
DEFAULT_CORPUS_DIR = Path(__file__).resolve().parents[2] / "data" / "corpus"

#: ``limit`` 的夹取区间（计划 §4.7①）。
LIMIT_MIN = 1
LIMIT_MAX = 20

#: BM25 的两个参数（计划 §4.7① 写死 —— 不调参、不承诺召回率）。
BM25_K1 = 1.2
BM25_B = 0.75

#: ``snippet`` 的长度上界（正文片段，不是整节）。
SNIPPET_MAX = 120

#: 生成用证据正文上界；远大于摘要，避免模型只看到一句残片。
EVIDENCE_MAX = 5000

#: 查询词元覆盖率下界：防止“傅里叶变换”只因共享“变换”两个字而被误召回。
MIN_QUERY_COVERAGE = 0.30

#: 相邻 chunk 作为弱上下文时的 BM25 权重。它只用于修复“题目在上一块、解答在下一块”的切块边界，
#: 不能把相邻正文当成当前 cite_id 的逐字证据。
NEIGHBOR_TOKEN_WEIGHT = 0.10

#: 上下文覆盖率必须高于普通门限，避免超纲问题借相邻段落里的通用词越过拒答边界。
MIN_CONTEXT_COVERAGE = 0.35

#: 强概念命中的旁路门限。只有同时满足完整的查询触发词和讲义标记词时才启用，避免把单一
#: 词元（例如“方差”）当成越过覆盖率门限的理由。
CONCEPT_GATE_MIN = 8.0

#: D2 检索模式；运行期答题使用 adaptive。
RETRIEVAL_MODES = frozenset({"bm25", "dense", "hybrid", "adaptive"})
RRF_K = 60
RRF_BM25_WEIGHT = 0.80
RRF_DENSE_WEIGHT = 0.20
CANDIDATE_LIMIT = 20

#: BGE v1.5 的 cosine 分数下限。阈值只用回归集校准，留出集只做最终复核；低于阈值的文档不进入
#: 神经 dense/hybrid 候选，避免语义模型把完全无关问题强行映射到某段讲义。
NEURAL_MIN_SCORE = 0.35

#: 知识页 profile：全部语料都可检索，但笔记块的最终排序分固定乘以此权重。
KNOWLEDGE_NOTE_BOOST = 1.15
RETRIEVAL_PROFILES = frozenset({"default", "knowledge"})

#: 讲义与项目知识点的稳定别名；只做确定性替换，不调用模型。
QUERY_SYNONYMS: "dict[str, tuple[str, ...]]" = {
    "贝叶斯公式": ("Bayes 公式",),
    "ARMA 模型": ("自回归滑动平均模型", "线性自回归滑动平均模型", "ARMA"),
    "随机变量": ("随机变量的引入", "随机试验结果的函数", "实值单值函数"),
    "其中一个变量的分布": ("边缘分布", "边缘分布律", "边缘概率密度"),
    "不假定总体分布": ("非参数 bootstrap", "非参数自助法", "bootstrap"),
    "重采样": ("bootstrap", "自助法", "重采样方法"),
    "平方的期望": ("方差", "Var(X)", "D(X)", "偏离程度"),
    "大数定律": ("大数律",),
    "De Morgan": ("De-Morgan",),
    "概率连续性": ("概率的连续性",),
    "方差": ("Var",),
    "协方差": ("Cov",),
    "数学期望": ("E",),
    "极大似然估计": ("ln P 最大",),
    "条件密度": ("条件概率密度", "f_{X|Y}", "f_{Y|X}", "归一化"),
    "二项分布": ("mathcal{B}", "C_n", "C_m", "展开式", "系数"),
    "贝叶斯更新": ("Bayes", "后验概率", "先验概率", "P(B|A)"),
    "后验概率": ("P(B|A)", "Bayes"),
    "独立变量": ("独立随机变量",),
    "乘积期望": ("E(XY)", "EXEY", "乘积的期望"),
    "重期望": ("条件数学期望", "E(E(X|Y))", "重期望公式"),
    "条件期望": ("条件数学期望", "E(X|Y)"),
    "母函数": ("g(s)", "h(s)", "aX+b"),
    "装配概率": ("P(X<Y)", "装入", "Gauss"),
    "二项式系数": ("C_n",),
    "arctan 变换": ("arctan",),
    "特征函数": ("phi",),
    "正负无穷": ("正无穷 负无穷",),
    "极限": ("lim",),
    "乘积的期望": ("E XY",),
    "三门问题": ("3号门 主持人",),
    "正无穷": ("infty",),
    "负无穷": ("-infty",),
}

#: 问句中的功能词不参与召回覆盖率，否则长问题会被自身噪声压到门限以下。
QUERY_STOP_PHRASES: "tuple[str, ...]" = (
    "是什么",
    "什么是",
    "定义",
    "如何",
    "怎样",
    "怎么",
    "是否成立",
    "是否",
    "起什么作用",
    "有什么关系",
    "之间的关系",
    "表示什么",
    "得到",
    "后的",
    "解释",
    "问题",
    "描述",
    "阶段",
    "作用",
)

#: 查询概念 → 讲义中的确定性符号；命中时给 BM25 加一个可解释的轻量短语权重。
CONCEPT_BOOSTS: "tuple[tuple[tuple[str, ...], tuple[str, ...], float], ...]" = (
    (("协方差", "方差"), ("Cov(", "operatorname{Cov}", "Var(", "operatorname{Var}"), 14.0),
    (("极大似然", "lambda"), ("ln P", "ln\\lambda", "lambda"), 10.0),
    (("二项式系数", "卷积"), ("C_n", "C_m", "展开式", "C_{m+n}"), 8.0),
    (("方差",), ("Var(", "\\operatorname{Var}"), 5.0),
    (("协方差",), ("Cov(", "\\operatorname{Cov}"), 5.0),
    (("条件密度",), ("f_{X|Y}", "f_{Y|X}", "条件密度"), 6.0),
    (("特征函数", "phi"), ("phi_", "phi_{", "特征函数"), 6.0),
    (("arctan",), ("arctan",), 10.0),
    (("乘积", "期望"), ("E(X_iX_j)", "EX_iEX_j", "E(XY)"), 6.0),
    (("几乎处处",), ("a.s.", "几乎处处"), 8.0),
    (("Chebyshev",), ("Chebyshev",), 8.0),
    (("特征函数", "独立"), ("phi_X", "phi_Y", "phi_", "特征函数"), 10.0),
    (("独立", "方差"), ("Var(", "X_iX_j", "相互独立"), 8.0),
    (("期望", "方差"), ("EX", "Var("), 8.0),
    (("三门", "后验"), ("A_1", "B|A", "3号门"), 10.0),
)

#: 需要多个标记**同时出现**才成立的强概念救援规则。用于避免 ``lim``、``F(x)`` 这类在讲义中
#: 到处存在的通用记号把普通覆盖率失败无差别地放行。
CONCEPT_RESCUES: "tuple[tuple[tuple[str, ...], tuple[tuple[str, ...], ...], float], ...]" = (
    (
        ("正负无穷", "极限"),
        (("x\\to\\infty", "x\\to+\\infty"), ("x\\to-\\infty", "x\\to -\\infty")),
        20.0,
    ),
)

#: 许可白名单枚举（``docs/02 §1.3`` 规则 1）—— ★ **不在枚举内的语料不可用**（不是"警告后照用"）。
LICENSE_WHITELIST = frozenset({"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "public-domain"})

#: front matter 六件（形状权威 ``docs/02 §1.3``）；缺任一件 ⇒ 该文件不可用。
FRONT_MATTER_FIELDS = ("cite_id", "title", "chapter", "license", "source_url", "fetched_at")

_ASCII_WORD = re.compile(r"[a-z0-9]+")
_CJK_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
_FRONT_MATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.DOTALL)


@dataclass(frozen=True)
class Document:
    """一份可用的语料小节（front matter 已过校验、正文已切词）。"""

    cite_id: str
    title: str
    chapter: int
    section: str
    license: str
    source_kind: str
    source_url: str
    source_rev: str
    body: str
    tokens: "tuple[str, ...]"
    neighbor_tokens: "tuple[str, ...]" = ()
    weighted_counts: "dict[str, float]" = field(default_factory=dict, compare=False, repr=False)
    context_length: float = 0.0
    corpus_document_frequencies: "dict[str, int]" = field(default_factory=dict, compare=False, repr=False)
    corpus_average_length: float = 0.0


def tokenize(text: str) -> "list[str]":
    """中文按 **2-gram**、英文/数字按**小写词**切分（决策 1A 的口径）。

    ★ 由 2-gram 的定义直接得到一条边界：**单个汉字的查询词元为空** ⇒ 检索走"无命中 ⇒
    `cite_unavailable`"（如实降级，不猜）。
    """
    lowered = text.lower()
    tokens = _ASCII_WORD.findall(lowered)
    for run in _CJK_RUN.findall(lowered):
        tokens.extend(run[index : index + 2] for index in range(len(run) - 1))
    return tokens


def clean_query(query: str) -> str:
    """移除问句功能词并压缩空白；不改变领域词和符号。"""
    cleaned = query
    for phrase in QUERY_STOP_PHRASES:
        cleaned = cleaned.replace(phrase, " ")
    return " ".join(cleaned.split())


def rewrite_query(query: str) -> str:
    """清理问句噪声，并**追加**讲义中的确定性别名。

    不能把中文原词直接替换成符号：``协方差`` 在某些规则顺序下会被 ``方差 → Var`` 误伤成
    ``协Var``，而 ``特征函数 → phi`` 又会丢掉原词。这里保留原查询，只追加最长匹配的别名；
    这样既增加讲义符号的召回面，也不破坏中文词法证据。
    """
    rewritten = clean_query(query)
    expansions: "list[str]" = []
    # 最长优先：先识别“协方差”，避免短的“方差”同时误判；所有匹配都基于同一份清理后文本，
    # 不对已经追加的展开串做二次替换。
    for source in sorted(QUERY_SYNONYMS, key=len, reverse=True):
        if source in rewritten:
            expansions.extend(QUERY_SYNONYMS[source])
    return " ".join([rewritten, *expansions]).strip()


def parse_front_matter(text: str) -> "tuple[dict[str, str], str] | None":
    """解析 ``---`` 包起来的 front matter（最小子集）；**没有就返回 ``None``**。"""
    match = _FRONT_MATTER.match(text)
    if match is None:
        return None
    fields: "dict[str, str]" = {}
    for line in match.group(1).splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, _, value = stripped.partition(":")
        fields[key.strip()] = value.strip().strip('"').strip("'")
    return fields, text[match.end() :]


def load_document(path: Path) -> "Document | None":
    """读一份语料；**不可用就返回 ``None``**（缺字段 / 许可不在白名单 / 读不了 / 正文为空）。"""
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    parsed = parse_front_matter(raw)
    if parsed is None:
        return None
    fields, body = parsed
    if any(not fields.get(name) for name in FRONT_MATTER_FIELDS):
        return None
    if fields["license"] not in LICENSE_WHITELIST:
        return None
    body = body.strip()
    if not body:
        return None
    try:
        chapter = int(fields["chapter"])
    except ValueError:
        return None
    source_kind = fields.get("source_kind", "note")
    if source_kind not in {"note", "exercise"}:
        return None
    return Document(
        cite_id=fields["cite_id"],
        title=fields["title"],
        chapter=chapter,
        section=fields.get("section", fields["title"]),
        license=fields["license"],
        source_kind=source_kind,
        source_url=fields["source_url"],
        source_rev=fields.get("source_rev", ""),
        body=body,
        tokens=tuple(tokenize(f"{fields['title']}\n{body}")),
    )


def _load_corpus_uncached(corpus_dir: Path) -> "list[Document]":
    """扫描并建立相邻 chunk 的弱上下文索引。"""
    if not corpus_dir.is_dir():
        return []
    documents = [document for path in sorted(corpus_dir.rglob("*.md")) if (document := load_document(path))]
    documents.sort(key=lambda document: document.cite_id)
    contextual: "list[Document]" = []
    for index, document in enumerate(documents):
        neighbors: "list[str]" = []
        # 习题已按“题目 + 解答”形成完整语义单元，不再引入跨题邻接；只有仍按窗口切分的
        # 笔记块需要相邻上下文来补全跨段定义/证明。
        if "笔记" in document.section:
            for neighbor_index in (index - 1, index + 1):
                if not 0 <= neighbor_index < len(documents):
                    continue
                neighbor = documents[neighbor_index]
                if (neighbor.chapter, neighbor.section) != (document.chapter, document.section):
                    continue
                neighbors.extend(neighbor.tokens)
        weighted = Counter(document.tokens)
        if neighbors:
            weighted.update(
                {
                    token: count * NEIGHBOR_TOKEN_WEIGHT
                    for token, count in Counter(neighbors).items()
                }
            )
        contextual.append(
            replace(
                document,
                neighbor_tokens=tuple(neighbors),
                weighted_counts=dict(weighted),
                context_length=sum(weighted.values()),
            )
        )
    if not contextual:
        return []
    document_frequencies: Counter[str] = Counter()
    for document in contextual:
        document_frequencies.update(set(document.weighted_counts))
    average_length = sum(document.context_length for document in contextual) / len(contextual)
    return [
        replace(
            document,
            corpus_document_frequencies=dict(document_frequencies),
            corpus_average_length=average_length,
        )
        for document in contextual
    ]


def _corpus_signature(corpus_dir: Path) -> "tuple[tuple[str, int, int], ...]":
    """返回语料路径、mtime 和大小签名，用于失效缓存。"""
    if not corpus_dir.is_dir():
        return ()
    return tuple(
        (str(path), path.stat().st_mtime_ns, path.stat().st_size)
        for path in sorted(corpus_dir.rglob("*.md"))
    )


@lru_cache(maxsize=8)
def _load_corpus_cached(corpus_dir: str, signature: "tuple[tuple[str, int, int], ...]") -> "tuple[Document, ...]":
    del signature  # 只参与缓存键；文件内容由 _load_corpus_uncached 读取。
    return tuple(_load_corpus_uncached(Path(corpus_dir)))


def load_corpus(corpus_dir: Path) -> "list[Document]":
    """扫描 ``corpus_dir/**/*.md``，返回可用文档（按 ``cite_id`` 升序 ⇒ 确定性）。

    解析结果按“目录 + 文件 mtime/大小签名”缓存；文件变化后自动失效。
    """
    directory = Path(corpus_dir)
    return list(_load_corpus_cached(str(directory), _corpus_signature(directory)))


def _concept_boost(query: str, document: Document) -> float:
    """返回查询与文档同时具备完整概念触发词和讲义标记时的可解释加权。"""
    haystack = f"{document.title}\n{document.section}\n{document.body}".lower()
    direct = sum(
        weight
        for triggers, markers, weight in CONCEPT_BOOSTS
        if all(trigger.lower() in query.lower() for trigger in triggers)
        and any(marker.lower() in haystack for marker in markers)
    )
    rescued = sum(
        weight
        for triggers, marker_groups, weight in CONCEPT_RESCUES
        if all(trigger.lower() in query.lower() for trigger in triggers)
        and all(any(marker.lower() in haystack for marker in group) for group in marker_groups)
    )
    return direct + rescued


def rank(
    query: str,
    documents: Sequence[Document],
    limit: int,
    *,
    profile: str = "default",
) -> "list[tuple[float, Document]]":
    """BM25 排序；**并列按 `cite_id` 升序**（同一份语料每次同一顺序）。"""
    effective_query = rewrite_query(query)
    terms = tokenize(effective_query)
    if not terms or not documents:
        return []
    counts_by_document = [document.weighted_counts or Counter(document.tokens) for document in documents]
    lengths = [document.context_length or len(document.tokens) for document in documents]
    average = documents[0].corpus_average_length or sum(lengths) / len(lengths)
    if documents[0].corpus_document_frequencies:
        document_frequencies = documents[0].corpus_document_frequencies
    else:
        document_frequencies = Counter()
        for counts in counts_by_document:
            document_frequencies.update(set(counts))

    scored: "list[tuple[float, Document]]" = []
    wanted = set(terms)
    for document, counts, length in zip(documents, counts_by_document, lengths):
        score = 0.0
        for term in wanted:
            frequency = counts.get(term, 0)
            if not frequency:
                continue
            seen = document_frequencies[term]
            inverse = math.log(1 + (len(documents) - seen + 0.5) / (seen + 0.5))
            denominator = frequency + BM25_K1 * (1 - BM25_B + BM25_B * length / average)
            score += inverse * frequency * (BM25_K1 + 1) / denominator
        own_coverage = len(wanted & set(document.tokens)) / len(wanted)
        context_coverage = len(wanted & (set(document.tokens) | set(document.neighbor_tokens))) / len(wanted)
        boost = _concept_boost(effective_query, document) if score > 0 else 0.0
        if score > 0 and (
            own_coverage >= MIN_QUERY_COVERAGE
            or context_coverage >= MIN_CONTEXT_COVERAGE
            or boost >= CONCEPT_GATE_MIN
        ):
            final_score = score + boost
            if profile == "knowledge" and document.source_kind == "note":
                final_score *= KNOWLEDGE_NOTE_BOOST
            scored.append((final_score, document))
    scored.sort(key=lambda item: (-item[0], item[1].cite_id))
    return scored[:limit]


def _coverage(terms: Sequence[str], document: Document) -> float:
    wanted = set(terms)
    return len(wanted & set(document.tokens)) / len(wanted) if wanted else 0.0


def dense_rank(
    query: str,
    documents: Sequence[Document],
    limit: int,
    *,
    provider: str = "hash",
    profile: str = "default",
) -> "list[tuple[float, Document]]":
    """本地向量检索；hash 使用覆盖率门限，神经 provider 使用 cosine 下限。"""
    effective = clean_query(query) if provider != "hash" else rewrite_query(query)
    terms = tokenize(effective)
    query_vector = embed_texts((effective,), provider=provider, query=True)[0]
    document_vectors = embed_texts(
        tuple(document.body for document in documents),
        provider=provider,
    )
    ranked: "list[tuple[float, Document]]" = []
    for document, document_vector in zip(documents, document_vectors):
        if provider == "hash" and _coverage(terms, document) < MIN_QUERY_COVERAGE:
            continue
        score = sum(a * b for a, b in zip(query_vector, document_vector))
        if profile == "knowledge" and document.source_kind == "note":
            score *= KNOWLEDGE_NOTE_BOOST
        accepted = score >= NEURAL_MIN_SCORE if provider != "hash" else score > 0
        if accepted:
            ranked.append((score, document))
    ranked.sort(key=lambda item: (-item[0], item[1].cite_id))
    return ranked[:limit]


def rrf_fuse(
    bm25: "list[tuple[float, Document]]",
    dense: "list[tuple[float, Document]]",
    limit: int,
    *,
    k: int = RRF_K,
    dense_weight: float = RRF_DENSE_WEIGHT,
) -> "list[tuple[float, Document]]":
    """倒数排名融合；BM25 与 cosine 分数不同尺度，不能直接相加。"""
    scores: "dict[str, float]" = {}
    documents: "dict[str, Document]" = {}
    for ranked, weight in ((bm25, 1.0 - dense_weight), (dense, dense_weight)):
        for position, (_, document) in enumerate(ranked, 1):
            documents[document.cite_id] = document
            scores[document.cite_id] = scores.get(document.cite_id, 0.0) + weight / (k + position)
    fused = [(scores[cite_id], document) for cite_id, document in documents.items()]
    fused.sort(key=lambda item: (-item[0], item[1].cite_id))
    return fused[:limit]


def snippet_of(document: Document, terms: Iterable[str]) -> str:
    """取**第一条含命中词元的行**（压缩空白后截断）；没有命中行就取正文首个非空行。

    ★ 只见正文 —— front matter（含 `cite_id` / `license` / `source_url`）不进 ``snippet``。
    """
    wanted = set(terms)
    fallback = ""
    for line in document.body.splitlines():
        collapsed = " ".join(line.split())
        if not collapsed:
            continue
        if not fallback:
            fallback = collapsed
        if wanted & set(tokenize(collapsed)):
            return collapsed[:SNIPPET_MAX]
    return fallback[:SNIPPET_MAX]


def _hit_row(
    document: Document,
    score: float,
    *,
    mode: str,
    provider: str,
    profile: str,
    terms: Iterable[str],
) -> "dict[str, Any]":
    return {
        "cite_id": document.cite_id,
        "title": document.title,
        "chapter": document.chapter,
        "section": document.section,
        "source_kind": document.source_kind,
        "license": document.license,
        "source_url": document.source_url,
        "source_rev": document.source_rev,
        "score": round(score, 6),
        "retrieval_mode": mode,
        "retrieval_profile": profile,
        "embedding_provider": provider,
        "embedding_model": embedding_model_id(provider),
        "snippet": snippet_of(document, terms),
        "excerpt": document.body[:1200],
        "content": document.body[:EVIDENCE_MAX],
    }


def documents_by_ids(
    cite_ids: Sequence[str], *, corpus_dir: "str | Path" = ""
) -> "list[Document]":
    """按请求顺序返回存在的语料块；未知 ID 不返回，由调用方显式报错。"""
    directory = Path(corpus_dir) if str(corpus_dir) else load_settings().corpus_dir
    index = {document.cite_id: document for document in load_corpus(directory)}
    return [index[cite_id] for cite_id in cite_ids if cite_id in index]


def hits_by_ids(cite_ids: Sequence[str], *, corpus_dir: "str | Path" = "") -> "list[dict[str, Any]]":
    """把选中的 corpus refs 转成与检索命中同形的 pinned 证据。"""
    return [
        _hit_row(
            document,
            1.0,
            mode="pinned",
            provider="hash",
            profile="knowledge",
            terms=(),
        )
        for document in documents_by_ids(cite_ids, corpus_dir=corpus_dir)
    ]


def search_with_status(
    query: str,
    *,
    corpus_dir: "str | Path" = "",
    limit: int = 5,
    mode: str = "bm25",
    embedding_provider: str = "hash",
    rrf_dense_weight: float = RRF_DENSE_WEIGHT,
    profile: str = "default",
) -> "tuple[ToolResult, str]":
    """检索本地教材语料（W4 · T1 的真实现）。

    命中 ⇒ 返回成功结果，且每条 ``hit`` 都带 ``cite_id``（F10 的验收对象）；否则**如实降级**。
    """
    if not isinstance(query, str) or not query.strip():
        return ToolResult(ok=False, reason=PARSE_ERROR), "parse_error"
    if mode not in RETRIEVAL_MODES:
        return ToolResult(ok=False, reason=PARSE_ERROR), "parse_error"
    if embedding_provider not in EMBEDDING_PROVIDERS:
        return ToolResult(ok=False, reason=PARSE_ERROR), "parse_error"
    if profile not in RETRIEVAL_PROFILES:
        return ToolResult(ok=False, reason=PARSE_ERROR), "parse_error"
    try:
        wanted = int(limit)
    except (TypeError, ValueError):
        wanted = LIMIT_MIN
    wanted = max(LIMIT_MIN, min(LIMIT_MAX, wanted))

    directory = Path(corpus_dir) if str(corpus_dir) else load_settings().corpus_dir
    if not directory.is_dir():
        return _degrade("corpus_missing"), "corpus_missing"
    documents = load_corpus(directory)
    if not documents:
        return _degrade("corpus_unusable"), "corpus_unusable"
    effective_query = rewrite_query(query)
    if mode == "bm25":
        hits = rank(query, documents, wanted, profile=profile)
    elif mode == "adaptive":
        hits = rank(query, documents, wanted, profile=profile) or dense_rank(
            query,
            documents,
            wanted,
            provider=embedding_provider,
            profile=profile,
        )
    elif mode == "dense":
        hits = dense_rank(
            query, documents, wanted, provider=embedding_provider, profile=profile
        )
    else:
        candidates = max(wanted, CANDIDATE_LIMIT)
        bm25 = rank(query, documents, candidates, profile=profile)
        dense = dense_rank(
            query,
            documents,
            candidates,
            provider=embedding_provider,
            profile=profile,
        )
        # D1/D2 的可信边界不变：BM25 没有命中时直接拒答，神经 dense 不能单独建立“有依据”。
        # BM25 已有依据时，hash 只做候选内重排；神经 provider 允许把语义近邻加入融合候选。
        if not bm25:
            dense = []
        elif embedding_provider == "hash":
            allowed = {document.cite_id for _, document in bm25}
            dense = [item for item in dense if item[1].cite_id in allowed]
        hits = rrf_fuse(
            bm25,
            dense,
            wanted,
            dense_weight=rrf_dense_weight,
        )
    if not hits:
        return _degrade("no_hit"), "no_hit"
    terms = tokenize(effective_query)
    rows = [
        _hit_row(
            document,
            score,
            mode=mode,
            provider=embedding_provider,
            profile=profile,
            terms=terms,
        )
        for score, document in hits
    ]
    # ★ `ok` 派生自"真的产出了命中行"（R-Q ②：成功标记不得是字面量）
    return (
        ToolResult(
            ok=bool(rows),
            value={
                "hits": rows,
                "retrieval_mode": mode,
                "retrieval_profile": profile,
                "embedding_provider": embedding_provider,
                "embedding_model": embedding_model_id(embedding_provider),
            },
        ),
        "ok" if rows else "no_hit",
    )


def search(
    query: str,
    *,
    corpus_dir: "str | Path" = "",
    limit: int = 5,
    mode: str = "bm25",
    embedding_provider: str = "hash",
    rrf_dense_weight: float = RRF_DENSE_WEIGHT,
    profile: str = "default",
) -> ToolResult:
    """兼容工具入口；状态细节由 ``search_with_status`` 提供给内部 API。"""
    result, _ = search_with_status(
        query,
        corpus_dir=corpus_dir,
        limit=limit,
        mode=mode,
        embedding_provider=embedding_provider,
        rrf_dense_weight=rrf_dense_weight,
        profile=profile,
    )
    return result


def _degrade(status: str) -> ToolResult:
    """如实降级：**一条对外码 + 一条 R-O 日志**（三类的差异只在日志里，不进 ``value``）。"""
    # ★ 诊断日志是 **best-effort**：审计日志未初始化时 `log_action` 会抛（R-O 故意如此），
    #   但降级路径**绝不能因此变成故障** —— CI 上没有 `backend/data/corpus` 时就走这里，
    #   2026-10-18 的两条 CI 红正是这个原因。
    try:
        log_action("retrieval.degrade", reason=CITE_UNAVAILABLE, status=status)
    except Exception:  # noqa: BLE001
        pass
    return ToolResult(ok=False, reason=CITE_UNAVAILABLE)


#: 工具入口 —— ``graph.state.ToolBox`` 按这个名字取（``app/tools/__init__.py`` 的约定）。
ENTRY = search

__all__ = [
    "BM25_B",
    "BM25_K1",
    "CANDIDATE_LIMIT",
    "clean_query",
    "DEFAULT_CORPUS_DIR",
    "Document",
    "EVIDENCE_MAX",
    "EMBEDDING_MODEL",
    "ENTRY",
    "CONCEPT_BOOSTS",
    "KNOWLEDGE_NOTE_BOOST",
    "FRONT_MATTER_FIELDS",
    "LICENSE_WHITELIST",
    "LIMIT_MAX",
    "LIMIT_MIN",
    "MIN_QUERY_COVERAGE",
    "MIN_CONTEXT_COVERAGE",
    "NEIGHBOR_TOKEN_WEIGHT",
    "NEURAL_MIN_SCORE",
    "QUERY_SYNONYMS",
    "QUERY_STOP_PHRASES",
    "RETRIEVAL_MODES",
    "RETRIEVAL_PROFILES",
    "RRF_BM25_WEIGHT",
    "RRF_DENSE_WEIGHT",
    "RRF_K",
    "SNIPPET_MAX",
    "load_corpus",
    "load_document",
    "parse_front_matter",
    "rank",
    "dense_rank",
    "documents_by_ids",
    "hits_by_ids",
    "rrf_fuse",
    "rewrite_query",
    "search",
    "search_with_status",
    "snippet_of",
    "tokenize",
]
