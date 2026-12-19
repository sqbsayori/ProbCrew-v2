"""概率可视化目录、参数校验与个人资产存储。

前端负责确定性计算和 SVG 绘制；本模块是公开目录与用户资产的权威层，负责
白名单、条件参数、采样预算、所有权、revision 和结构化检索。
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import time
import uuid
from typing import Any, Callable, Mapping

from app.core.errors import AppError
from app.core.paging import decode as decode_cursor
from app.core.paging import encode as encode_cursor
from app.learning import catalog

MAX_SERIES = 4
MAX_SAMPLE_TOTAL = 2_000_000
MAX_ASSETS = 200
MAX_SPEC_BYTES = 64 * 1024
RENDERER_VERSION = "v1"

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
_KC = re.compile(r"^kc_[a-z0-9_]+$")

DISTRIBUTIONS: tuple[dict[str, Any], ...] = (
    {"id": "bernoulli", "label": "0-1 分布", "support_type": "discrete", "formula_id": "fm_bernoulli", "kc_ids": ["kc_discrete_pmf"]},
    {"id": "binomial", "label": "二项分布", "support_type": "discrete", "formula_id": "fm_binomial", "kc_ids": ["kc_binomial_distribution"]},
    {"id": "negative_binomial", "label": "负二项分布", "support_type": "discrete", "formula_id": "fm_negative_binomial", "kc_ids": ["kc_negative_binomial_distribution"]},
    {"id": "geometric", "label": "几何分布", "support_type": "discrete", "formula_id": "fm_geometric", "kc_ids": ["kc_geometric_distribution"]},
    {"id": "hypergeometric", "label": "超几何分布", "support_type": "discrete", "formula_id": "fm_hypergeometric", "kc_ids": ["kc_hypergeometric_distribution"]},
    {"id": "poisson", "label": "泊松分布", "support_type": "discrete", "formula_id": "fm_poisson", "kc_ids": ["kc_poisson_distribution"]},
    {"id": "uniform", "label": "均匀分布", "support_type": "continuous", "formula_id": "fm_uniform", "kc_ids": ["kc_uniform_distribution"]},
    {"id": "exponential", "label": "指数分布", "support_type": "continuous", "formula_id": "fm_exponential", "kc_ids": ["kc_exponential_distribution"]},
    {"id": "normal", "label": "正态分布", "support_type": "continuous", "formula_id": "fm_normal_density", "kc_ids": ["kc_normal_distribution"]},
    {"id": "chi_square", "label": "χ² 分布", "support_type": "continuous", "formula_id": "fm_chi_square_distribution", "kc_ids": ["kc_chi_square_distribution"]},
    {"id": "student_t", "label": "t 分布", "support_type": "continuous", "formula_id": "fm_t_distribution", "kc_ids": ["kc_t_distribution"]},
    {"id": "f", "label": "F 分布", "support_type": "continuous", "formula_id": "fm_f_distribution", "kc_ids": ["kc_f_distribution"]},
)
_DIST = {item["id"]: item for item in DISTRIBUTIONS}


_DISTRIBUTION_ALIASES = {
    "t": "student_t",
    "t分布": "student_t",
    "tdistribution": "student_t",
    "studentt": "student_t",
    "studenttdistribution": "student_t",
    "chi2": "chi_square",
    "chi2分布": "chi_square",
    "χ2": "chi_square",
    "χ2分布": "chi_square",
    "χ²": "chi_square",
    "χ²分布": "chi_square",
    "卡方": "chi_square",
    "卡方分布": "chi_square",
    "f": "f",
    "f分布": "f",
    "fdistribution": "f",
}


def canonical_distribution_id(value: str) -> str:
    """把目录查询里的常见分布别名归一为 DISTRIBUTIONS 的规范 id。"""
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    if raw in _DIST:
        return raw
    compact = re.sub(r"[\s_\-]+", "", raw)
    if compact in _DISTRIBUTION_ALIASES:
        return _DISTRIBUTION_ALIASES[compact]
    for item in DISTRIBUTIONS:
        label = str(item["label"] or "")
        candidates = {
            re.sub(r"[\s_\-]+", "", str(item["id"])),
            re.sub(r"[\s_\-]+", "", label.lower()),
            re.sub(r"[\s_\-]+", "", label.replace("分布", "").lower()),
        }
        if compact in {candidate for candidate in candidates if candidate}:
            return str(item["id"])
    return raw


def _fail(message: str, field: str = "") -> None:
    detail = {"field": field} if field else None
    raise AppError("invalid_argument", message, detail)


def _finite(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        _fail("参数必须是有限数值", field)
    return float(value)


def _number(params: Mapping[str, Any], name: str, *, minimum: float, maximum: float, integer: bool = False) -> float:
    if name not in params:
        _fail(f"缺少参数 {name}", name)
    value = _finite(params[name], name)
    if integer and not value.is_integer():
        _fail(f"参数 {name} 必须是整数", name)
    if not minimum <= value <= maximum:
        _fail(f"参数 {name} 超出范围", name)
    return value


def _distribution_parameters(distribution: str, params: Mapping[str, Any]) -> "dict[str, float]":
    if distribution not in _DIST:
        _fail("分布类型不在白名单内", "distribution")
    values: dict[str, float] = {}
    if distribution == "bernoulli":
        values["p"] = _number(params, "p", minimum=0, maximum=1)
    elif distribution == "binomial":
        values["n"] = _number(params, "n", minimum=1, maximum=10000, integer=True)
        values["p"] = _number(params, "p", minimum=0, maximum=1)
    elif distribution == "negative_binomial":
        values["r"] = _number(params, "r", minimum=1, maximum=10000, integer=True)
        values["p"] = _number(params, "p", minimum=0.000001, maximum=1)
    elif distribution == "geometric":
        values["p"] = _number(params, "p", minimum=0.000001, maximum=1)
    elif distribution == "hypergeometric":
        values["N"] = _number(params, "N", minimum=2, maximum=100000, integer=True)
        values["K"] = _number(params, "K", minimum=0, maximum=values["N"], integer=True)
        values["n"] = _number(params, "n", minimum=1, maximum=10000, integer=True)
        if values["n"] > values["N"]:
            _fail("抽样数 n 不能大于总体 N", "n")
    elif distribution == "poisson":
        values["lambda"] = _number(params, "lambda", minimum=0, maximum=10000)
    elif distribution == "uniform":
        values["min"] = _number(params, "min", minimum=-1_000_000, maximum=1_000_000)
        values["max"] = _number(params, "max", minimum=-1_000_000, maximum=1_000_000)
        if values["min"] >= values["max"]:
            _fail("均匀分布要求 min < max", "min")
    elif distribution == "exponential":
        values["lambda"] = _number(params, "lambda", minimum=0.000001, maximum=10000)
    elif distribution == "normal":
        values["mean"] = _number(params, "mean", minimum=-1_000_000, maximum=1_000_000)
        values["stddev"] = _number(params, "stddev", minimum=0.000001, maximum=1_000_000)
    elif distribution in {"chi_square", "student_t"}:
        values["df"] = _number(params, "df", minimum=0.000001, maximum=100000)
    elif distribution == "f":
        values["df1"] = _number(params, "df1", minimum=0.000001, maximum=100000)
        values["df2"] = _number(params, "df2", minimum=0.000001, maximum=100000)
    return values


def _valid_id(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 128 or not _ID.match(value):
        _fail("标识符格式不合法", field)
    return value


def _string_list(value: Any, field: str, *, maximum: int, min_items: int = 0) -> list[str]:
    if not isinstance(value, list) or not min_items <= len(value) <= maximum:
        _fail("数组长度不合法", field)
    return [str(item) for item in value]


def _validate_spec(spec: Any) -> "dict[str, Any]":
    if not isinstance(spec, dict):
        _fail("可视化 spec 必须是对象")
    encoded = json.dumps(spec, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_SPEC_BYTES:
        _fail("可视化 spec 超过 64 KB")
    kind = spec.get("kind")
    if kind not in {"pmf_pdf_cdf", "bayes_update", "clt_sampling", "distribution_experiment"}:
        _fail("可视化类型不在白名单内", "kind")
    title = spec.get("title")
    if not isinstance(title, str) or not 1 <= len(title) <= 120:
        _fail("标题长度必须为 1–120", "title")
    concept_ids = _string_list(spec.get("concept_ids"), "concept_ids", maximum=20, min_items=1)
    if any(not _KC.match(item) for item in concept_ids):
        _fail("知识点 ID 不合法", "concept_ids")
    evidence_refs = _string_list(spec.get("evidence_refs", []), "evidence_refs", maximum=30)
    explanation_points = _string_list(spec.get("explanation_points", []), "explanation_points", maximum=20)
    if any(not item or len(item) > 500 for item in explanation_points):
        _fail("解释要点长度不合法", "explanation_points")

    if kind == "pmf_pdf_cdf":
        series = spec.get("series")
        if not isinstance(series, list) or not 1 <= len(series) <= MAX_SERIES:
            _fail("分布图必须包含 1–4 个序列", "series")
        categories: set[str] = set()
        for index, item in enumerate(series):
            if not isinstance(item, dict):
                _fail("序列必须是对象", f"series[{index}]")
            dist = item.get("distribution")
            params = item.get("parameters")
            if not isinstance(params, dict):
                _fail("序列参数必须是对象", f"series[{index}].parameters")
            _distribution_parameters(str(dist), params)
            categories.add(_DIST[str(dist)]["support_type"])
        if len(categories) != 1:
            _fail("同一图内的序列必须同为离散或同为连续分布", "series")
        display = spec.get("display")
        if not isinstance(display, dict) or not isinstance(display.get("views"), list):
            _fail("缺少显示配置", "display")
        allowed = {"pmf", "cdf"} if "discrete" in categories else {"pdf", "cdf"}
        if not display["views"] or any(view not in allowed for view in display["views"]):
            _fail("显示模式与分布类型不匹配", "display.views")
        if "selected_x" in display:
            _finite(display["selected_x"], "display.selected_x")
    elif kind == "bayes_update":
        params = spec.get("parameters")
        hypotheses = params.get("hypotheses") if isinstance(params, dict) else None
        if not isinstance(hypotheses, list) or not 2 <= len(hypotheses) <= 20:
            _fail("贝叶斯更新需要 2–20 个假设", "parameters.hypotheses")
        prior_sum = 0.0
        for index, item in enumerate(hypotheses):
            if not isinstance(item, dict) or not isinstance(item.get("label"), str) or not item["label"]:
                _fail("假设名称不能为空", f"parameters.hypotheses[{index}]")
            prior_sum += _number(item, "prior", minimum=0, maximum=1)
            _number(item, "likelihood", minimum=0, maximum=1)
        if abs(prior_sum - 1.0) > 1e-6:
            _fail("先验概率之和必须为 1", "parameters.hypotheses")
    else:
        params = spec.get("parameters")
        if not isinstance(params, dict):
            _fail("缺少参数对象", "parameters")
        dist = params.get("base_distribution") if kind == "clt_sampling" else params.get("distribution")
        dist_params = params.get("distribution_parameters")
        if not isinstance(dist_params, dict):
            _fail("缺少分布参数", "parameters.distribution_parameters")
        _distribution_parameters(str(dist), dist_params)
        sample_size = _number(params, "sample_size", minimum=1, maximum=100000, integer=True)
        repetitions = _number(params, "repetitions", minimum=10, maximum=100000, integer=True)
        _number(params, "seed", minimum=0, maximum=2147483647, integer=True)
        if sample_size * repetitions > MAX_SAMPLE_TOTAL:
            _fail("采样总量超过 200 万，请降低样本量或重复次数", "parameters")
    return spec


def spec_hash(spec: Mapping[str, Any]) -> str:
    canonical = dict(spec)
    canonical.pop("visualization_id", None)
    raw = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    import hashlib
    return hashlib.sha256(raw).hexdigest()


def _formula(fm_id: str) -> "dict[str, Any]":
    found = catalog.find_formula_by_id(fm_id)
    if found is None:
        raise AppError("dependency_unavailable", f"公式资产缺少 {fm_id}")
    return found


def _distribution_asset(definition: Mapping[str, Any]) -> "dict[str, Any]":
    defaults: dict[str, dict[str, float]] = {
        "bernoulli": {"p": 0.5},
        "binomial": {"n": 10, "p": 0.3},
        "negative_binomial": {"r": 5, "p": 0.4},
        "geometric": {"p": 0.3},
        "hypergeometric": {"N": 50, "K": 10, "n": 8},
        "poisson": {"lambda": 3},
        "uniform": {"min": 0, "max": 1},
        "exponential": {"lambda": 1},
        "normal": {"mean": 0, "stddev": 1},
        "chi_square": {"df": 5},
        "student_t": {"df": 8},
        "f": {"df1": 6, "df2": 20},
    }
    discrete = definition["support_type"] == "discrete"
    spec = {
        "contract_type": "visualization_spec",
        "visualization_id": f"vizstd_{definition['id']}",
        "kind": "pmf_pdf_cdf",
        "title": definition["label"],
        "concept_ids": definition["kc_ids"],
        "series": [{
            "series_id": "series_1",
            "label": definition["label"],
            "distribution": definition["id"],
            "parameters": defaults[definition["id"]],
        }],
        "display": {"views": ["pmf" if discrete else "pdf", "cdf"]},
        "evidence_refs": [],
        "explanation_points": ["调整参数观察曲线形状与集中程度的变化。"],
        "renderer_version": RENDERER_VERSION,
    }
    _validate_spec(spec)
    return {
        "asset_id": f"vizstd_{definition['id']}",
        "title": definition["label"],
        "summary": f"查看{definition['label']}的概率分布、累积概率和参数影响。",
        "kind": "pmf_pdf_cdf",
        "source": "builtin",
        "distribution_ids": [definition["id"]],
        "kc_ids": definition["kc_ids"],
        "tags": ["教材分布", "参数实验"],
        "formula_ids": [definition["formula_id"]],
        "evidence_query": definition["label"],
        "spec": spec,
    }


STANDARD_ASSETS: tuple[dict[str, Any], ...] = tuple(_distribution_asset(item) for item in DISTRIBUTIONS) + (
    {
        "asset_id": "vizstd_bayes_disease",
        "title": "贝叶斯后验更新",
        "summary": "观察先验、检测灵敏度和假阳性率如何共同决定后验。",
        "kind": "bayes_update",
        "source": "builtin",
        "distribution_ids": [],
        "kc_ids": ["kc_bayes_formula"],
        "tags": ["贝叶斯", "教师演示"],
        "formula_ids": ["fm_bayes"],
        "evidence_query": "贝叶斯公式 疾病检测",
        "spec": {
            "contract_type": "visualization_spec", "visualization_id": "vizstd_bayes_disease",
            "kind": "bayes_update", "title": "贝叶斯后验更新", "concept_ids": ["kc_bayes_formula"],
            "parameters": {"hypotheses": [
                {"label": "患病", "prior": 0.01, "likelihood": 0.95},
                {"label": "未患病", "prior": 0.99, "likelihood": 0.05},
            ]}, "evidence_refs": [], "explanation_points": ["先验低不代表后验一定低。"], "renderer_version": RENDERER_VERSION,
        },
    },
    {
        "asset_id": "vizstd_clt_uniform",
        "title": "中心极限定理",
        "summary": "重复抽取均匀分布样本，观察样本均值的抽样分布。",
        "kind": "clt_sampling", "source": "builtin", "distribution_ids": ["uniform"],
        "kc_ids": ["kc_central_limit_theorem"], "tags": ["CLT", "抽样实验"],
        "formula_ids": ["fm_central_limit"], "evidence_query": "中心极限定理 样本均值",
        "spec": {
            "contract_type": "visualization_spec", "visualization_id": "vizstd_clt_uniform",
            "kind": "clt_sampling", "title": "中心极限定理", "concept_ids": ["kc_central_limit_theorem"],
            "parameters": {"base_distribution": "uniform", "distribution_parameters": {"min": 0, "max": 1},
                           "sample_size": 30, "repetitions": 1000, "seed": 20261204},
            "evidence_refs": [], "explanation_points": ["样本量增大时，样本均值趋近正态。"], "renderer_version": RENDERER_VERSION,
        },
    },
    {
        "asset_id": "vizstd_experiment_poisson",
        "title": "泊松分布抽样实验",
        "summary": "比较理论概率与经验频率，观察大数定律。",
        "kind": "distribution_experiment", "source": "builtin", "distribution_ids": ["poisson"],
        "kc_ids": ["kc_poisson_distribution", "kc_law_large_numbers"], "tags": ["抽样实验", "大数定律"],
        "formula_ids": ["fm_poisson", "fm_law_large_numbers"], "evidence_query": "泊松分布 大数定律",
        "spec": {
            "contract_type": "visualization_spec", "visualization_id": "vizstd_experiment_poisson",
            "kind": "distribution_experiment", "title": "泊松分布抽样实验",
            "concept_ids": ["kc_poisson_distribution"], "parameters": {
                "distribution": "poisson", "distribution_parameters": {"lambda": 3},
                "sample_size": 80, "repetitions": 1000, "seed": 20261204,
            }, "evidence_refs": [], "explanation_points": ["样本增多时，经验频率接近理论概率。"], "renderer_version": RENDERER_VERSION,
        },
    },
)


def visualization_catalog() -> "dict[str, Any]":
    formulas = {item["formula_id"]: _formula(item["formula_id"]) for item in DISTRIBUTIONS}
    formulas["fm_bayes"] = _formula("fm_bayes")
    formulas["fm_central_limit"] = _formula("fm_central_limit")
    formulas["fm_law_large_numbers"] = _formula("fm_law_large_numbers")
    return {"version": "v1", "distributions": list(DISTRIBUTIONS), "assets": list(STANDARD_ASSETS), "formulas": formulas}


def _row_summary(row: sqlite3.Row) -> "dict[str, Any]":
    return {
        "asset_id": row["asset_id"], "title": row["title"], "summary": row["summary"],
        "kind": row["kind"], "distribution_ids": json.loads(row["distribution_ids"]),
        "kc_ids": json.loads(row["kc_ids"]), "tags": json.loads(row["tags"]),
        "source_kind": row["source_kind"], "parent_asset_id": row["parent_asset_id"],
        "revision": row["revision"], "created_at": row["created_at"], "updated_at": row["updated_at"],
        "last_used_at": row["last_used_at"],
    }


def _row_detail(row: sqlite3.Row) -> "dict[str, Any]":
    result = _row_summary(row)
    result["spec"] = json.loads(row["spec_json"])
    result["spec_hash"] = row["spec_hash"]
    return result


def _get_row(conn: sqlite3.Connection, user_id: str, asset_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM student_visualization_asset WHERE user_id = ? AND asset_id = ?",
        (user_id, asset_id),
    ).fetchone()
    if row is None:
        raise AppError("not_found", "可视化资产不存在")
    return row


def get_preferences(conn: sqlite3.Connection, user_id: str) -> "dict[str, Any]":
    row = conn.execute("SELECT * FROM student_preference WHERE user_id = ?", (user_id,)).fetchone()
    return {
        "allow_personal_visualization_recall": bool(row["allow_personal_visualization_recall"]) if row else False,
        "updated_at": row["updated_at"] if row else None,
    }


def set_preferences(conn: sqlite3.Connection, user_id: str, allowed: bool) -> "dict[str, Any]":
    now = time.time()
    conn.execute(
        "INSERT INTO student_preference(user_id, allow_personal_visualization_recall, updated_at)"
        " VALUES(?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET"
        " allow_personal_visualization_recall=excluded.allow_personal_visualization_recall,"
        " updated_at=excluded.updated_at",
        (user_id, int(bool(allowed)), now),
    )
    conn.commit()
    return get_preferences(conn, user_id)


def list_assets(conn: sqlite3.Connection, user_id: str, *, query: str = "", kind: str = "",
                distribution: str = "", kc_id: str = "", limit: int = 20,
                cursor: "str | None" = None) -> "dict[str, Any]":
    rows = conn.execute(
        "SELECT * FROM student_visualization_asset WHERE user_id = ?"
        " ORDER BY COALESCE(last_used_at, updated_at) DESC, asset_id ASC",
        (user_id,),
    ).fetchall()
    needle = query.strip().lower()
    filtered: list[sqlite3.Row] = []
    for row in rows:
        if kind and row["kind"] != kind:
            continue
        if distribution and distribution not in json.loads(row["distribution_ids"]):
            continue
        if kc_id and kc_id not in json.loads(row["kc_ids"]):
            continue
        haystack = " ".join((row["title"], row["summary"], row["tags"])).lower()
        if needle and needle not in haystack:
            continue
        filtered.append(row)
    start = 0
    if cursor:
        payload = decode_cursor(cursor)
        start = payload.get("i") if isinstance(payload.get("i"), int) else 0
        if start < 0 or start > len(filtered):
            raise AppError("invalid_argument", "游标不合法", {"field": "cursor"})
    window = filtered[start:start + limit]
    next_cursor = encode_cursor({"i": start + limit}) if start + limit < len(filtered) else None
    return {"items": [_row_summary(row) for row in window], "next_cursor": next_cursor}


def get_asset(conn: sqlite3.Connection, user_id: str, asset_id: str) -> "dict[str, Any]":
    row = _get_row(conn, user_id, asset_id)
    conn.execute("UPDATE student_visualization_asset SET last_used_at = ? WHERE asset_id = ?", (time.time(), asset_id))
    conn.commit()
    return _row_detail(row)


def save_asset(conn: sqlite3.Connection, user_id: str, payload: Mapping[str, Any]) -> "tuple[dict[str, Any], bool]":
    spec = _validate_spec(payload.get("spec"))
    digest = spec_hash(spec)
    existing = conn.execute(
        "SELECT * FROM student_visualization_asset WHERE user_id = ? AND spec_hash = ?",
        (user_id, digest),
    ).fetchone()
    if existing is not None:
        return _row_detail(existing), False
    count = conn.execute("SELECT COUNT(*) AS n FROM student_visualization_asset WHERE user_id = ?", (user_id,)).fetchone()["n"]
    if count >= MAX_ASSETS:
        raise AppError("conflict", "个人可视化资产已达到 200 个上限")
    asset_id = f"vizusr_{uuid.uuid4().hex[:16]}"
    parent_asset_id = payload.get("parent_asset_id")
    if parent_asset_id:
        _get_row(conn, user_id, str(parent_asset_id))
    stored_spec = dict(spec)
    stored_spec["visualization_id"] = asset_id
    distributions: list[str] = []
    if spec["kind"] == "pmf_pdf_cdf":
        distributions = sorted({item["distribution"] for item in spec["series"]})
    else:
        parameters = spec.get("parameters", {})
        dist = parameters.get("base_distribution") or parameters.get("distribution")
        distributions = [dist] if dist else []
    now = time.time()
    title = str(payload.get("title") or spec["title"]).strip()
    summary = str(payload.get("summary") or "").strip()
    tags = payload.get("tags") or []
    if not title or len(title) > 120 or len(summary) > 500 or not isinstance(tags, list) or len(tags) > 10:
        _fail("资产标题、摘要或标签长度不合法")
    conn.execute(
        "INSERT INTO student_visualization_asset"
        " (asset_id,user_id,title,summary,spec_json,spec_hash,kind,distribution_ids,kc_ids,tags,"
        " source_kind,source_session_id,source_turn_id,source_prompt_summary,parent_asset_id,"
        " visibility,revision,renderer_version,created_at,updated_at,last_used_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'private',1,?,?,?,?)",
        (asset_id, user_id, title, summary, json.dumps(stored_spec, ensure_ascii=False, separators=(",", ":")),
         digest, spec["kind"], json.dumps(distributions), json.dumps(spec["concept_ids"]),
         json.dumps([str(tag)[:64] for tag in tags], ensure_ascii=False),
         payload.get("source_kind") or "page_saved", payload.get("source_session_id"),
         payload.get("source_turn_id"), str(payload.get("source_prompt_summary") or "")[:200] or None,
         parent_asset_id, spec.get("renderer_version") or RENDERER_VERSION, now, now, now),
    )
    conn.commit()
    return _row_detail(_get_row(conn, user_id, asset_id)), True


def update_asset(conn: sqlite3.Connection, user_id: str, asset_id: str,
                 payload: Mapping[str, Any]) -> "dict[str, Any]":
    row = _get_row(conn, user_id, asset_id)
    expected = payload.get("expected_revision")
    if expected is None or int(expected) != int(row["revision"]):
        raise AppError("conflict", "资产已被更新，请刷新后再保存")
    spec = _validate_spec(payload.get("spec") or json.loads(row["spec_json"]))
    stored_spec = dict(spec)
    stored_spec["visualization_id"] = asset_id
    title = str(payload.get("title") if payload.get("title") is not None else row["title"]).strip()
    summary = str(payload.get("summary") if payload.get("summary") is not None else row["summary"]).strip()
    tags = payload.get("tags") if payload.get("tags") is not None else json.loads(row["tags"])
    if not title or len(title) > 120 or len(summary) > 500 or not isinstance(tags, list) or len(tags) > 10:
        _fail("资产标题、摘要或标签长度不合法")
    if spec["kind"] == "pmf_pdf_cdf":
        distribution_ids = sorted({item["distribution"] for item in spec["series"]})
    else:
        dist = spec.get("parameters", {}).get("base_distribution") or spec.get("parameters", {}).get("distribution")
        distribution_ids = [dist] if dist else []
    conn.execute(
        "UPDATE student_visualization_asset SET title=?,summary=?,spec_json=?,spec_hash=?,kind=?,"
        "distribution_ids=?,kc_ids=?,tags=?,renderer_version=?,revision=revision+1,updated_at=? WHERE asset_id=?",
        (title, summary, json.dumps(stored_spec, ensure_ascii=False, separators=(",", ":")), spec_hash(spec),
         spec["kind"], json.dumps(distribution_ids), json.dumps(spec["concept_ids"]),
         json.dumps([str(tag)[:64] for tag in tags], ensure_ascii=False), spec.get("renderer_version") or RENDERER_VERSION,
         time.time(), asset_id),
    )
    conn.commit()
    return _row_detail(_get_row(conn, user_id, asset_id))


def delete_asset(conn: sqlite3.Connection, user_id: str, asset_id: str) -> None:
    _get_row(conn, user_id, asset_id)
    conn.execute("DELETE FROM student_visualization_asset WHERE user_id = ? AND asset_id = ?", (user_id, asset_id))
    conn.commit()


def search_personal_assets(conn: sqlite3.Connection, user_id: str, *, query: str = "", selected_asset_id: str | None = None) -> "dict[str, Any]":
    preferences = get_preferences(conn, user_id)
    if not preferences["allow_personal_visualization_recall"] and not selected_asset_id:
        return {"status": "personal_assets_disabled", "items": []}
    if selected_asset_id:
        row = _get_row(conn, user_id, selected_asset_id)
        item = _row_summary(row)
        item["match_reason"] = "用户从个人资产页主动带入"
        return {"status": "ok", "items": [item]}
    listed = list_assets(conn, user_id, query=query, limit=10)
    for item in listed["items"]:
        item["match_reason"] = "个人资产结构化匹配"
    return {"status": "ok", "items": listed["items"]}


def query_visualization_catalog(
    conn: sqlite3.Connection,
    user_id: str,
    *,
    scope: str = "auto",
    query: str = "",
    kind: str = "",
    distribution: str = "",
    kc_id: str = "",
    selected_asset_id: str | None = None,
    limit: int = 10,
) -> "dict[str, Any]":
    """Agent 只读检索入口：标准资产优先、个人资产需同意或主动带入。

    返回紧凑摘要而非完整 spec，让后续工具用 asset_id 打开或派生，避免把整份配置
    重复塞回模型上下文。
    """
    if scope not in {"auto", "standard", "mine"}:
        _fail("scope 必须是 auto、standard 或 mine", "scope")
    if limit < 1 or limit > 20:
        _fail("limit 必须在 1–20", "limit")
    distribution = canonical_distribution_id(distribution)
    needle = query.strip().lower()
    items: list[dict[str, Any]] = []
    if scope in {"auto", "standard"}:
        for asset in STANDARD_ASSETS:
            if kind and asset["kind"] != kind:
                continue
            if distribution and distribution not in asset["distribution_ids"]:
                continue
            if kc_id and kc_id not in asset["kc_ids"]:
                continue
            haystack = " ".join((asset["title"], asset["summary"], " ".join(asset["tags"]))).lower()
            if needle and needle not in haystack:
                continue
            items.append({
                "source": "builtin", "asset_id": asset["asset_id"], "title": asset["title"],
                "summary": asset["summary"], "kind": asset["kind"],
                "distribution_ids": asset["distribution_ids"], "kc_ids": asset["kc_ids"],
                "tags": asset["tags"], "match_reason": "标准/教师资产匹配",
            })
            if len(items) >= limit:
                break
    personal_status = "not_requested"
    if len(items) < limit and scope in {"auto", "mine"}:
        personal = search_personal_assets(
            conn, user_id, query=query, selected_asset_id=selected_asset_id
        )
        personal_status = personal["status"]
        for item in personal["items"]:
            if kind and item["kind"] != kind:
                continue
            if distribution and distribution not in item["distribution_ids"]:
                continue
            if kc_id and kc_id not in item["kc_ids"]:
                continue
            item["source"] = "personal"
            items.append(item)
            if len(items) >= limit:
                break
    if items:
        status = "ok"
    elif scope == "mine" and personal_status == "personal_assets_disabled":
        status = "personal_assets_disabled"
    else:
        status = "empty"
    return {"status": status, "items": items[:limit], "personal_status": personal_status}
