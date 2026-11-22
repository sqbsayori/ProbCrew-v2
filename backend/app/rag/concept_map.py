"""知识点到课程证据的持久路由；只依赖内容资产和本地索引，不调用模型。"""
from __future__ import annotations

import json
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping, Sequence

from app.core.config import Settings
from app.rag import repository

_CONTENT_DIR = Path(__file__).resolve().parents[3] / "content"
_MAP_FILENAME = "concept-map.json"
_NORMALIZE = re.compile(r"[^0-9a-z\u3400-\u9fff]+")

#: 名称与讲义词不完全一致时的确定性别名。公式库中的名称会自动追加。
CONCEPT_ALIASES: "dict[str, tuple[str, ...]]" = {
    "kc_event_operation": ("事件的运算", "事件的关系与运算"),
    "kc_classical_probability": ("古典概型", "等可能概型"),
    "kc_total_probability": ("全概率公式", "全概率"),
    "kc_bayes_formula": ("贝叶斯公式", "贝叶斯", "Bayes"),
    "kc_random_variable": ("随机变量的定义", "随机变量的引入"),
    "kc_discrete_pmf": ("离散型随机变量", "分布律", "分布列"),
    "kc_continuous_density": ("连续型随机变量", "概率密度"),
    "kc_distribution_function": ("分布函数",),
    "kc_joint_distribution": ("联合分布", "联合分布函数"),
    "kc_marginal_distribution": ("边缘分布", "边缘分布律", "边缘概率密度"),
    "kc_conditional_distribution": ("条件分布", "条件分布律", "条件概率密度"),
    "kc_function_distribution": ("随机变量函数的分布", "两个随机变量的函数的分布"),
    "kc_independence": ("事件独立性", "相互独立"),
    "kc_normal_sum": ("正态变量的线性组合", "正态变量之和", "正态变量的和"),
    "kc_moment": ("原点矩", "中心矩", "混合矩"),
    "kc_population_sample": ("总体与样本", "总体", "样本值"),
    "kc_sample_statistic": ("样本统计量", "统计量"),
    "kc_sampling_distribution_mean": ("样本均值的抽样分布", "样本均值的分布"),
    "kc_chi_square_distribution": ("卡方分布", "χ2 分布", "χ²分布"),
    "kc_sampling_distribution_variance": ("样本方差的抽样分布", "样本方差的分布"),
    "kc_method_of_moments": ("矩估计", "矩估计法"),
    "kc_maximum_likelihood": ("极大似然估计", "最大似然估计"),
    "kc_interval_estimation": ("区间估计", "置信区间"),
    "kc_hypothesis_testing": ("假设检验",),
    "kc_t_distribution": ("t 分布", "t分布"),
    "kc_z_test": ("z 检验", "z检验"),
    "kc_t_test": ("t 检验", "t检验"),
    "kc_f_distribution": ("F 分布", "F分布"),
    "kc_p_value": ("p 值", "p值"),
    "kc_anova": ("方差分析",),
    "kc_regression": ("回归分析", "线性回归"),
    "kc_bootstrap": ("bootstrap", "自助法"),
    "kc_random_process_basic": ("随机过程的概念", "随机过程的统计描述"),
    "kc_markov_property": ("马尔可夫性",),
    "kc_transition_matrix": ("转移概率矩阵",),
    "kc_stationary_distribution": ("平稳分布",),
    "kc_ergodicity": ("遍历性",),
    "kc_poisson_process": ("泊松过程",),
    "kc_brownian_motion": ("维纳过程",),
    "kc_wide_sense_stationary": ("宽平稳", "平稳随机过程"),
    "kc_autocovariance": ("自协方差", "相关函数"),
    "kc_autocorrelation": ("自相关", "相关函数"),
    "kc_arma_model": ("ARMA", "自回归滑动平均模型"),
    "kc_forecasting": ("预测",),
    "kc_white_noise": ("白噪声",),
    "kc_ma1_process": ("MA(1)", "MA（1）", "移动平均"),
    "kc_ar1_process": ("AR(1)", "AR（1）", "自回归"),
    "kc_yule_walker": ("Yule-Walker", "尤尔-沃克"),
}


def normalize(value: Any) -> str:
    return _NORMALIZE.sub("", str(value or "").lower())


def _content_documents() -> "tuple[dict[str, Any], dict[str, Any]]":
    dag = json.loads((_CONTENT_DIR / "dag.json").read_text(encoding="utf-8"))
    formula = json.loads((_CONTENT_DIR / "formula.json").read_text(encoding="utf-8"))
    return dag, formula


def _aliases() -> "dict[str, tuple[str, ...]]":
    dag, formula = _content_documents()
    aliases: "dict[str, set[str]]" = {}
    for item in dag.get("items", []):
        kc_id = str(item.get("kc_id") or "")
        name = str(item.get("name") or "").strip()
        if not kc_id:
            continue
        values = aliases.setdefault(kc_id, set())
        if name:
            values.add(name)
        values.update(CONCEPT_ALIASES.get(kc_id, ()))
    for item in formula.get("items", []):
        name = str(item.get("name") or "").strip()
        for kc_id in item.get("kc_ids") or []:
            if name and kc_id in aliases:
                aliases[kc_id].add(name)
    return {kc_id: tuple(sorted((value for value in values if len(normalize(value)) >= 2), key=len, reverse=True)) for kc_id, values in aliases.items()}


def map_path(settings: Settings) -> Path:
    return settings.rag_index_path.parent / _MAP_FILENAME


def build_concept_map(settings: Settings, *, source: str = "local") -> "dict[str, Any]":
    """从当前已发布索引生成 `concept-map.json`。"""
    if source not in repository.PRIMARY_SOURCES:
        raise ValueError("未知检索来源")
    conn = repository.initialize(settings)
    try:
        revision = str(conn.execute("SELECT value FROM rag_index_meta WHERE key='index_revision'").fetchone()["value"])
        scopes = ("legacy", "local") if source == "hybrid" else (source,)
        marks = ",".join("?" for _ in scopes)
        rows = conn.execute(
            "SELECT c.cite_id,c.body,c.heading_path FROM rag_chunk c "
            "JOIN rag_document d ON d.published_version_id=c.version_id AND d.status!='deleted' "
            f"WHERE d.source_scope IN ({marks}) ORDER BY c.cite_id",
            scopes,
        ).fetchall()
        conn.commit()
    finally:
        conn.close()
    chunks = [
        {
            "cite_id": str(row["cite_id"]),
            "body": str(row["body"] or ""),
            "heading": " / ".join(json.loads(row["heading_path"] or "[]")),
        }
        for row in rows
    ]
    dag, _ = _content_documents()
    alias_map = _aliases()
    concepts: "dict[str, Any]" = {}
    for item in dag.get("items", []):
        kc_id = str(item.get("kc_id") or "")
        if not kc_id:
            continue
        scored: "list[tuple[float, str]]" = []
        for chunk in chunks:
            heading = normalize(chunk["heading"])
            body = normalize(chunk["body"])
            best = 0.0
            for alias in alias_map.get(kc_id, ()):
                term = normalize(alias)
                if not term:
                    continue
                if term in heading:
                    best = max(best, 30.0 + len(term))
                elif len(term) >= 3 and term in body:
                    count = min(body.count(term), 4)
                    best = max(best, 3.0 * count + len(term))
            if best >= 6.0:
                scored.append((best, chunk["cite_id"]))
        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        concepts[kc_id] = {
            "name": str(item.get("name") or kc_id),
            "chapter": item.get("chapter"),
            "dependencies": list(item.get("depends_on") or []),
            "aliases": list(alias_map.get(kc_id, ())),
            "cite_ids": [cite_id for _, cite_id in scored[:8]],
        }
    manifest = {
        "source": source,
        "index_revision": revision,
        "generated_at": time.time(),
        "concepts": concepts,
        "unmapped": [kc_id for kc_id, item in concepts.items() if not item["cite_ids"]],
    }
    path = map_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
    return manifest


@lru_cache(maxsize=8)
def _load_cached(path: str, mtime_ns: int, revision: str) -> "dict[str, Any] | None":
    del mtime_ns, revision
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def load_concept_map(settings: Settings, revision: str) -> "dict[str, Any] | None":
    path = map_path(settings)
    try:
        stat = path.stat()
    except OSError:
        return None
    manifest = _load_cached(str(path.resolve()), stat.st_mtime_ns, revision)
    if not manifest or str(manifest.get("index_revision")) != str(revision):
        return None
    return manifest


def detect_concepts(query: str, manifest: Mapping[str, Any]) -> "tuple[list[str], list[str]]":
    text = normalize(query)
    spans: "list[tuple[int, int, str]]" = []
    for kc_id, item in (manifest.get("concepts") or {}).items():
        for alias in item.get("aliases") or []:
            term = normalize(alias)
            start = text.find(term) if term else -1
            if start >= 0:
                spans.append((start, start + len(term), kc_id))
    spans.sort(key=lambda item: (-(item[1] - item[0]), item[0], item[2]))
    direct: "list[str]" = []
    occupied: "list[tuple[int, int]]" = []
    for start, end, kc_id in spans:
        if any(start < used_end and end > used_start for used_start, used_end in occupied):
            continue
        occupied.append((start, end))
        if kc_id not in direct:
            direct.append(kc_id)
    dependencies: "list[str]" = []
    for kc_id in direct:
        for dependency in (manifest["concepts"].get(kc_id) or {}).get("dependencies") or []:
            if dependency not in direct and dependency not in dependencies and dependency in manifest["concepts"]:
                dependencies.append(dependency)
    return direct, dependencies


def route(
    ranked: Sequence["tuple[float, dict[str, Any]]"],
    query: str,
    chunks: Sequence[Mapping[str, Any]],
    manifest: "Mapping[str, Any] | None",
) -> "tuple[list[tuple[float, dict[str, Any]]], dict[str, Any]]":
    """按命中的知识点及其一级前置关系加权；无映射时保持原排序。"""
    if not manifest:
        return list(ranked), {"detected": [], "dependencies": [], "route_cite_ids": [], "unmapped": []}
    direct, dependencies = detect_concepts(query, manifest)
    if not direct:
        return list(ranked), {"detected": [], "dependencies": [], "route_cite_ids": [], "unmapped": []}
    unmapped = [
        kc_id for kc_id in direct
        if not (manifest["concepts"].get(kc_id) or {}).get("cite_ids")
    ]
    direct_ids = {
        cite_id
        for kc_id in direct
        for cite_id in (manifest["concepts"].get(kc_id) or {}).get("cite_ids", [])
    }
    dependency_ids = {
        cite_id
        for kc_id in dependencies
        for cite_id in (manifest["concepts"].get(kc_id) or {}).get("cite_ids", [])
    }
    by_cite = {str(chunk["cite_id"]): dict(chunk) for chunk in chunks}
    scores = {str(chunk["cite_id"]): float(score) for score, chunk in ranked}
    anchor = max(scores.values(), default=1.0)
    for cite_id in direct_ids:
        if cite_id in by_cite:
            scores[cite_id] = scores.get(cite_id, anchor * 0.18) + anchor * 0.22
    for cite_id in dependency_ids - direct_ids:
        if cite_id in by_cite:
            scores[cite_id] = scores.get(cite_id, anchor * 0.08) + anchor * 0.08
    routed = sorted(((score, by_cite[cite_id]) for cite_id, score in scores.items()), key=lambda item: (-item[0], item[1]["cite_id"]))
    return routed, {
        "detected": direct,
        "dependencies": dependencies,
        "route_cite_ids": sorted(direct_ids | dependency_ids),
        "unmapped": unmapped,
    }


__all__ = [
    "CONCEPT_ALIASES",
    "build_concept_map",
    "detect_concepts",
    "load_concept_map",
    "map_path",
    "normalize",
    "route",
]
