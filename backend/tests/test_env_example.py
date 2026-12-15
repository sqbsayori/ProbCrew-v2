"""`.env.example` 的防漂移：配置面必须与代码读取的旋钮一一对应。

为什么值得一条用例
------------------
配置项是最容易"文档写了、代码不读"或"代码读了、示例没写"的地方；
而这两类漂移都不会让任何测试变红 —— 直到部署当天才发现。
本用例把 `.env.example` 的键集合钉住：新增/删除配置旋钮时必须同步改示例。
"""
from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_EXAMPLE = REPO_ROOT / ".env.example"

#: 代码实际读取的全部旋钮（`backend/app/core/config.py` + `graph/runner.py`）。
EXPECTED_KEYS = {
    "PROBCREW_DEPLOYMENT",
    "PROBCREW_DB_PATH",
    "PROBCREW_LOG_DIR",
    "PROBCREW_CONTENT_DIR",
    "PROBCREW_CORPUS_DIR",
    "PROBCREW_LOCAL_DOCS_DIR",
    "PROBCREW_RAG_INDEX_PATH",
    "PROBCREW_RAG_MANIFESTS_DIR",
    "PROBCREW_RAG_SOURCE",
    "PROBCREW_RAG_EMBEDDING_PROVIDER",
    "PROBCREW_RAG_WORKER_ENABLED",
    "PROBCREW_RAG_UPLOAD_MAX_BYTES",
    "PROBCREW_RAG_UPLOAD_MAX_FILES",
    "PROBCREW_RAG_UPLOAD_TOTAL_BYTES",
    "PROBCREW_EMBEDDING_MODEL_DIR",
    "ASSISTANT_MODE",
    "ASSISTANT_PLANNER_MODE",
    "PROBCREW_HITL_TIMEOUT_S",
}

#: 明确**不允许**出现在示例里的名字（凭据只走请求头，不落任何配置）。
FORBIDDEN_KEY_HINTS = ("API_KEY", "SECRET", "PASSWORD", "TOKEN")


def _entries() -> "dict[str, str]":
    entries: dict[str, str] = {}
    for raw in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        entries[key.strip()] = value.strip()
    return entries


def test_env_example_lists_every_config_knob() -> None:
    keys = set(_entries())
    assert keys == EXPECTED_KEYS, (
        f"缺少：{sorted(EXPECTED_KEYS - keys)}\n"
        f"多出：{sorted(keys - EXPECTED_KEYS)}\n"
        "—— 新增/删除配置旋钮时请同步 `.env.example`。"
    )


def test_env_example_contains_no_credentials() -> None:
    for key in _entries():
        assert not any(hint in key.upper() for hint in FORBIDDEN_KEY_HINTS), (
            f"{key} 看起来是凭据；凭据只允许走 X-Model-Key，不得写进配置示例"
        )


def test_env_example_defaults_are_safe() -> None:
    entries = _entries()
    assert entries["PROBCREW_DEPLOYMENT"] == "hosted", "缺省必须是远程托管（拒绝 loopback）"
    assert entries["ASSISTANT_MODE"] in {"legacy", "agent"}
    assert entries["ASSISTANT_PLANNER_MODE"] in {"strict", "guided", "adaptive"}
