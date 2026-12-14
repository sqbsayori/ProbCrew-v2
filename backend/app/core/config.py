"""配置读取 —— W0b · 卡2 · 第①步（docs/06 §12.3）。

W0 最小集只含两个路径配置：
- ``log_dir``     日志目录（R-O：默认 ``backend/data/logs/``，docs/02 §1.4 规则 1 / ADR-0005）
- ``content_dir`` 内容资产目录（默认 ``content/``，W2 判定链吃题库时使用）
- ``corpus_dir`` L1 教材语料目录（默认 ``backend/data/corpus/``）

★ **W1 增量（2026-10-16）**：加第三个路径 ``db_path`` —— L2 库文件（``docs/03 §2`` 只写了
``backend/data/*.sqlite``，**没定文件名**；首次取值见 :data:`DB_FILENAME`）。它放在本模块而不是
`core/db.py` 的原因：配置与**读配置的模块**不能互相 import（`core` 的允许依赖只有 `app.core`，
`db.py` 从本模块取，方向单向）。⇒ 库文件名这件"配置"与日志目录、内容目录同级。
★ **跨域记账（`docs/05 §3` 规则 1）**：`docs/03 §2` 的骨架行需补这个文件名，`docs/**`
的唯一写入域是**架构与集成** ⇒ 本模块只提供取值，落笔请域1 执行。

约定：
- 环境变量前缀 ``PROBCREW_``（``PROBCREW_LOG_DIR`` / ``PROBCREW_CONTENT_DIR`` / ``PROBCREW_CORPUS_DIR`` / ``PROBCREW_DB_PATH``）；
- 纯标准库实现（不引入 pydantic-settings；依赖口径归模块一，docs/03 §8.4 三个待定问题）；
- 路径解析失败不在此处兜底 —— 目录由使用方按需创建（logging 模块创建日志目录，db 模块创建库目录）。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ENV_PREFIX = "PROBCREW_"

#: 部署形态（`docs/02 §1.5①`）。★ 权威实现在 `app.main.resolve_deployment`；
#: 这里只提供 **api 层可读的同一判据**，避免 `api/` 为了一个布尔值 import `main`
#: （那会形成 api → main → api 的循环）。
DEPLOYMENT_ENV = "PROBCREW_DEPLOYMENT"
DEPLOYMENT_HOSTED = "hosted"
DEPLOYMENT_SINGLE = "single"

#: 日志轮转参数（docs/02 §1.4 规则 1：10MB × 5）
LOG_MAX_BYTES = 10 * 1024 * 1024
LOG_BACKUP_COUNT = 5

#: ★ **首次取值**（W1，2026-10-16）：L2 库文件名。`docs/03 §2` 只写到 `backend/data/*.sqlite`。
#: `backend/data/**` 是 deny-by-default 忽略的运行时目录（`.gitignore`），所以这个文件名
#: **不需要入仓白名单**；但它是"库在哪"的唯一来源，散在各处就会出现"两个进程开两个库"。
DB_FILENAME = "probcrew.sqlite"

ASSISTANT_MODE_ENV = "ASSISTANT_MODE"
ASSISTANT_MODES = frozenset({"legacy", "agent"})
ASSISTANT_PLANNER_MODE_ENV = "ASSISTANT_PLANNER_MODE"
ASSISTANT_PLANNER_MODES = frozenset({"strict", "guided", "adaptive"})


@dataclass(frozen=True)
class Settings:
    """进程级只读配置。"""

    log_dir: Path
    content_dir: Path
    corpus_dir: Path
    #: ★ W1 增量：L2 库文件（`backend/data/<DB_FILENAME>`）。
    db_path: Path
    local_docs_dir: Path
    rag_index_path: Path
    rag_manifests_dir: Path
    rag_source: str = "legacy"
    rag_embedding_provider: str = "bge-small-zh-v1.5"
    rag_worker_enabled: bool = True
    assistant_mode: str = "legacy"
    assistant_planner_mode: str = "guided"
    rag_upload_max_bytes: int = 52_428_800
    rag_upload_max_files: int = 20
    rag_upload_total_bytes: int = 1_073_741_824
    log_max_bytes: int = LOG_MAX_BYTES
    log_backup_count: int = LOG_BACKUP_COUNT


def _repo_root() -> Path:
    """仓库根 = ``backend/app/core/config.py`` 上溯 3 级。"""
    return Path(__file__).resolve().parents[3]


def resolve_assistant_mode(env: "dict[str, str] | None" = None) -> str:
    """解析综合助手模式；缺省 legacy，坏值拒绝启动。"""
    source = os.environ if env is None else env
    value = source.get(ASSISTANT_MODE_ENV, "legacy").strip().lower()
    if value not in ASSISTANT_MODES:
        raise ValueError(f"{ASSISTANT_MODE_ENV} 必须是 legacy 或 agent")
    return value


def resolve_assistant_planner_mode(env: "dict[str, str] | None" = None) -> str:
    """解析 Agent 规划模式；缺省 guided，坏值拒绝启动。"""
    source = os.environ if env is None else env
    value = source.get(ASSISTANT_PLANNER_MODE_ENV, "guided").strip().lower()
    if value not in ASSISTANT_PLANNER_MODES:
        raise ValueError(f"{ASSISTANT_PLANNER_MODE_ENV} 必须是 strict、guided 或 adaptive")
    return value


def load_settings(env: "dict[str, str] | None" = None) -> Settings:
    """从环境变量读取配置；未设置时取仓库内的约定默认值。

    显式接收 ``env`` 参数是为了可测试（纯函数风格，无隐式全局读取）。
    """
    source = os.environ if env is None else env
    root = _repo_root()
    return Settings(
        log_dir=Path(source.get(ENV_PREFIX + "LOG_DIR", str(root / "backend" / "data" / "logs"))),
        content_dir=Path(source.get(ENV_PREFIX + "CONTENT_DIR", str(root / "content"))),
        corpus_dir=Path(source.get(ENV_PREFIX + "CORPUS_DIR", str(root / "backend" / "data" / "corpus"))),
        db_path=Path(source.get(ENV_PREFIX + "DB_PATH", str(root / "backend" / "data" / DB_FILENAME))),
        local_docs_dir=Path(source.get(ENV_PREFIX + "LOCAL_DOCS_DIR", str(root / "backend" / "data" / "local_docs"))),
        rag_index_path=Path(source.get(ENV_PREFIX + "RAG_INDEX_PATH", str(root / "backend" / "data" / "rag" / "index.sqlite"))),
        rag_manifests_dir=Path(source.get(ENV_PREFIX + "RAG_MANIFESTS_DIR", str(root / "backend" / "data" / "rag" / "manifests"))),
        rag_source=source.get(ENV_PREFIX + "RAG_SOURCE", "legacy").strip().lower(),
        rag_embedding_provider=source.get(
            ENV_PREFIX + "RAG_EMBEDDING_PROVIDER", "bge-small-zh-v1.5"
        ).strip().lower(),
        rag_worker_enabled=source.get(ENV_PREFIX + "RAG_WORKER_ENABLED", "1").strip().lower()
        not in {"0", "false", "no", "off"},
        rag_upload_max_bytes=int(source.get(ENV_PREFIX + "RAG_UPLOAD_MAX_BYTES", "52428800")),
        rag_upload_max_files=int(source.get(ENV_PREFIX + "RAG_UPLOAD_MAX_FILES", "20")),
        rag_upload_total_bytes=int(source.get(ENV_PREFIX + "RAG_UPLOAD_TOTAL_BYTES", "1073741824")),
        assistant_mode=resolve_assistant_mode(source),
        assistant_planner_mode=resolve_assistant_planner_mode(source),
    )


def deployment_allows_loopback(env: "dict[str, str] | None" = None) -> bool:
    """P1 的**服务端那一半**：仅 `PROBCREW_DEPLOYMENT=single` 时允许本机端点。

    ★ 缺省与坏值都按 `hosted`（拒绝）处理 —— 与 `main.resolve_deployment` 的
      "缺省取最严档 / 坏值拒绝启动"一致；启动阶段已经拒绝坏值，请求期不必再抛。
    """
    source = os.environ if env is None else env
    return source.get(DEPLOYMENT_ENV, "").strip().lower() == DEPLOYMENT_SINGLE
