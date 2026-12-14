"""L2 数据层入口（连接 + **唯一建表入口**）—— W1 · 首发建表项（docs/06 §14.2）。

★ **为什么这个文件在 `core/` 而不是 `identity/` 或 `learning/`** —— 这是推论，不是偏好：

1. `docs/02 §3.6` 要求「**只有一个建表入口**，幂等」（分两处建表必出"某个入口漏建了表"，
   症状是运行时的 ``no such table``）；
2. 十一张表**横跨两域**：``student_user`` / ``student_token`` / ``student_audit`` 归 `identity/`，
   ``student_qa_log`` / ``student_hint_log`` / ``student_attempt`` / ``student_mastery``、
   可视化资产以及案例进度/尝试归 `learning/`
   （`docs/02 §3.1` 的"谁写"列）；
3. 而 `docs/03 §3.1` 的允许依赖是：`identity/` → `app.core` · `learning/` → `app.core` `app.domain`
   —— **`learning/` 不得 import `identity/`**（`scripts/verify.sh` 的 `import_direction()` 用白名单硬拦）；
4. ⇒ **唯一能同时被两者 import 的层只有 `core/`**。"一个入口"于是是**结构上成立**的，
   而不是靠"记得两边都建表"的自觉。

**代价（记账，`docs/05 §3` 规则 1）**：`docs/03 §2` 把 `core/` 描述为「配置 / 统一错误体 / 日志」，
本文件是**骨架增量**；`§3.1` 的 `core` 行同步说明。两处回写**归架构与集成**（`docs/**` 的唯一写入域），
本域只提供内容。

纪律（`docs/02 §3.6`，逐条落在这里）：
- 并发写：``WAL`` + ``busy_timeout=5000``（:func:`connect`）；
- 建表：**唯一入口 · 幂等**（:func:`ensure_schema` 全部 ``IF NOT EXISTS``，全部 < 5 条语句清单）；
- 写事务：**显式 ``commit()``**（:func:`ensure_schema` 末尾），连接生命周期由调用方管
  （HTTP 面是 `api/deps.py` 的依赖 ``yield``；CLI 与用例用 ``with closing(...)``）；
- 备份**不得文件级 ``cp``**：开了 WAL 之后必须 ``Connection.backup()``（属 N19 / `scripts/backup.py`，
  W5 · 域1；本文件只保证 WAL 真的开着，用例断言 ``PRAGMA journal_mode == 'wal'``）。

纯标准库（`sqlite3`，无 ORM —— `docs/02 §1.2`）。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.core.config import DB_FILENAME, Settings, load_settings

__all__ = [
    "BUSY_TIMEOUT_MS",
    "DB_FILENAME",
    "SCHEMA_SQL",
    "TABLE_NAMES",
    "connect",
    "db_path",
    "ensure_schema",
    "initialize",
    "probe_readable",
]

#: 并发争用的自动重试窗口（`docs/02 §3.6` 首次取值：5000ms）。
BUSY_TIMEOUT_MS = 5000

#: 学生数据表（`docs/02 §3.1`）。用例逐条断言它们都在 `sqlite_master` 里。
TABLE_NAMES: tuple[str, ...] = (
    "student_user",
    "student_token",
    "student_audit",
    "student_qa_log",
    "student_hint_log",
    "student_attempt",
    "student_mastery",
    "student_preference",
    "student_visualization_asset",
    "student_case_progress",
    "student_case_attempt",
    "student_assistant_session",
)

#: 建表语句清单（幂等）。**只增不改**：已发布后改列须走迁移，而 v2 是新库、无迁移负担（ADR-0003）。
SCHEMA_SQL: tuple[str, ...] = (
    # ---- identity/ 三张 -------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS student_user (
      user_id        TEXT PRIMARY KEY,
      username       TEXT NOT NULL COLLATE NOCASE UNIQUE,
      password_hash  TEXT NOT NULL,
      display_name   TEXT NOT NULL DEFAULT '',
      role           TEXT NOT NULL CHECK (role IN ('student','admin')),
      status         TEXT NOT NULL CHECK (status IN ('active','disabled','deleted')),
      created_at     REAL NOT NULL,
      created_by     TEXT,
      last_login_at  REAL,
      failed_count   INTEGER NOT NULL DEFAULT 0,
      locked_until   REAL,
      must_change_pw INTEGER NOT NULL DEFAULT 0 CHECK (must_change_pw IN (0,1)),
      notice_ack_at  REAL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_user_role_status ON student_user(role, status)",
    """
    CREATE TABLE IF NOT EXISTS student_token (
      token_hash TEXT PRIMARY KEY,
      user_id    TEXT NOT NULL REFERENCES student_user(user_id) ON DELETE CASCADE,
      issued_at  REAL NOT NULL,
      expires_at REAL NOT NULL,
      revoked    INTEGER NOT NULL DEFAULT 0 CHECK (revoked IN (0,1))
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_token_user_revoked ON student_token(user_id, revoked)",
    """
    CREATE TABLE IF NOT EXISTS student_audit (
      audit_id   TEXT PRIMARY KEY,
      actor_id   TEXT NOT NULL,
      actor_role TEXT NOT NULL CHECK (actor_role IN ('student','admin')),
      target_id  TEXT,
      action     TEXT NOT NULL,
      detail     TEXT NOT NULL DEFAULT '{}',
      created_at REAL NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_audit_actor ON student_audit(actor_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_audit_target ON student_audit(target_id, created_at)",
    # ---- learning/ 四张 -------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS student_qa_log (
      qa_id      TEXT PRIMARY KEY,
      user_id    TEXT NOT NULL REFERENCES student_user(user_id) ON DELETE CASCADE,
      query      TEXT NOT NULL,
      answer     TEXT,
      provider   TEXT,
      model      TEXT,
      egress     TEXT NOT NULL CHECK (egress IN ('loopback','remote')),
      created_at REAL NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_qa_user_created ON student_qa_log(user_id, created_at)",
    """
    CREATE TABLE IF NOT EXISTS student_hint_log (
      hint_id    TEXT PRIMARY KEY,
      user_id    TEXT NOT NULL REFERENCES student_user(user_id) ON DELETE CASCADE,
      item_id    TEXT NOT NULL,
      session_id TEXT NOT NULL,
      level      INTEGER NOT NULL CHECK (level BETWEEN 1 AND 3),
      served_at  REAL NOT NULL,
      attempt_id TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_hint_user_item_session ON student_hint_log(user_id, item_id, session_id)",
    "CREATE INDEX IF NOT EXISTS ix_hint_user_item ON student_hint_log(user_id, item_id)",
    """
    CREATE TABLE IF NOT EXISTS student_attempt (
      attempt_id        TEXT PRIMARY KEY,
      user_id           TEXT NOT NULL REFERENCES student_user(user_id) ON DELETE CASCADE,
      item_id           TEXT NOT NULL,
      session_id        TEXT NOT NULL,
      kc_ids            TEXT NOT NULL CHECK (kc_ids <> '[]'),
      correct           INTEGER,
      score             REAL,
      answer_raw        TEXT NOT NULL,
      answer_normalized TEXT,
      expected          TEXT NOT NULL,
      hint_used         INTEGER NOT NULL DEFAULT 0,
      duration_ms       INTEGER,
      attempt_no        INTEGER NOT NULL,
      source            TEXT NOT NULL,
      grader            TEXT NOT NULL,
      created_at        REAL NOT NULL,
      asset_version     TEXT NOT NULL,
      mistake_id        TEXT,
      mistake_matched   INTEGER NOT NULL DEFAULT 0 CHECK (mistake_matched IN (0,1)),
      UNIQUE (user_id, item_id, attempt_no)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_attempt_user_created ON student_attempt(user_id, created_at DESC, attempt_id)",
    "CREATE INDEX IF NOT EXISTS ix_attempt_user_item ON student_attempt(user_id, item_id)",
    """
    CREATE TABLE IF NOT EXISTS student_mastery (
      user_id    TEXT NOT NULL REFERENCES student_user(user_id) ON DELETE CASCADE,
      topic      TEXT NOT NULL,
      attempts   INTEGER NOT NULL DEFAULT 0,
      correct    INTEGER NOT NULL DEFAULT 0,
      updated_at REAL NOT NULL,
      PRIMARY KEY (user_id, topic)
    )
    """,
    # ---- personal visualization preferences and assets ---------------------
    """
    CREATE TABLE IF NOT EXISTS student_preference (
      user_id TEXT PRIMARY KEY REFERENCES student_user(user_id) ON DELETE CASCADE,
      allow_personal_visualization_recall INTEGER NOT NULL DEFAULT 0
        CHECK (allow_personal_visualization_recall IN (0,1)),
      updated_at REAL NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS student_visualization_asset (
      asset_id          TEXT PRIMARY KEY,
      user_id           TEXT NOT NULL REFERENCES student_user(user_id) ON DELETE CASCADE,
      title             TEXT NOT NULL,
      summary           TEXT NOT NULL DEFAULT '',
      spec_json         TEXT NOT NULL,
      spec_hash         TEXT NOT NULL,
      kind              TEXT NOT NULL,
      distribution_ids  TEXT NOT NULL DEFAULT '[]',
      kc_ids            TEXT NOT NULL DEFAULT '[]',
      tags              TEXT NOT NULL DEFAULT '[]',
      source_kind       TEXT NOT NULL CHECK (source_kind IN ('agent_generated','page_saved')),
      source_session_id TEXT,
      source_turn_id    TEXT,
      source_prompt_summary TEXT,
      parent_asset_id   TEXT REFERENCES student_visualization_asset(asset_id) ON DELETE SET NULL,
      visibility        TEXT NOT NULL DEFAULT 'private' CHECK (visibility = 'private'),
      revision          INTEGER NOT NULL DEFAULT 1 CHECK (revision > 0),
      renderer_version  TEXT NOT NULL,
      created_at        REAL NOT NULL,
      updated_at        REAL NOT NULL,
      last_used_at      REAL,
      UNIQUE (user_id, spec_hash)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_viz_asset_user_updated ON student_visualization_asset(user_id, updated_at DESC)",
    "CREATE INDEX IF NOT EXISTS ix_viz_asset_parent ON student_visualization_asset(parent_asset_id)",
    # ---- independent case progress and deterministic checkpoint attempts ---------
    """
    CREATE TABLE IF NOT EXISTS student_case_progress (
      user_id             TEXT NOT NULL REFERENCES student_user(user_id) ON DELETE CASCADE,
      case_id             TEXT NOT NULL,
      case_version        TEXT NOT NULL,
      status              TEXT NOT NULL DEFAULT 'in_progress'
                            CHECK (status IN ('in_progress','completed')),
      current_step_id     TEXT NOT NULL,
      completed_step_ids  TEXT NOT NULL DEFAULT '[]',
      prediction_choice   TEXT,
      parameter_snapshot  TEXT NOT NULL DEFAULT '{}',
      hint_count          INTEGER NOT NULL DEFAULT 0 CHECK (hint_count >= 0),
      started_at          REAL NOT NULL,
      updated_at          REAL NOT NULL,
      completed_at        REAL,
      PRIMARY KEY (user_id, case_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_case_progress_user_updated ON student_case_progress(user_id, updated_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS student_case_attempt (
      attempt_id      TEXT PRIMARY KEY,
      user_id         TEXT NOT NULL REFERENCES student_user(user_id) ON DELETE CASCADE,
      case_id         TEXT NOT NULL,
      case_version    TEXT NOT NULL,
      step_id         TEXT NOT NULL,
      checkpoint_id   TEXT NOT NULL,
      answer_id       TEXT NOT NULL,
      correct         INTEGER NOT NULL CHECK (correct IN (0,1)),
      hint_used       INTEGER NOT NULL DEFAULT 0 CHECK (hint_used IN (0,1)),
      created_at      REAL NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_case_attempt_user_created ON student_case_attempt(user_id, created_at DESC, attempt_id)",
    """
    CREATE TABLE IF NOT EXISTS student_assistant_session (
      user_id              TEXT NOT NULL REFERENCES student_user(user_id) ON DELETE CASCADE,
      session_id           TEXT NOT NULL,
      summary_json         TEXT NOT NULL DEFAULT '{}',
      recent_messages_json TEXT NOT NULL DEFAULT '[]',
      summary_version      INTEGER NOT NULL DEFAULT 1 CHECK (summary_version > 0),
      last_turn_id         TEXT,
      created_at           REAL NOT NULL,
      updated_at           REAL NOT NULL,
      PRIMARY KEY (user_id, session_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_assistant_session_user_updated ON student_assistant_session(user_id, updated_at DESC)",)

#: 已建表的库文件（进程内缓存）—— 让"每个请求都建一次表"不必发生，而入口**仍然只有一个**。
_initialized: set[str] = set()


def db_path(settings: "Settings | None" = None) -> Path:
    """L2 库文件路径：默认 ``backend/data/<DB_FILENAME>``，``PROBCREW_DB_PATH`` 可覆盖。"""
    resolved = load_settings() if settings is None else settings
    return Path(resolved.db_path)


def connect(path: "str | Path | None" = None) -> sqlite3.Connection:
    """开一个连接，并把三条 PRAGMA 摆好（`docs/02 §3.6`）。

    - ``journal_mode=WAL`` —— 读写不互相阻塞（单 worker 下前端轮询不会卡住作答）；
    - ``busy_timeout=5000`` —— 短时争用自动重试而不是立刻 ``database is locked``；
    - ``foreign_keys=ON`` —— **必须显式开**（SQLite 默认关）：关掉时
      ``student_token`` / 四张学习表的 ``ON DELETE CASCADE`` 会**静默不生效**，
      于是 F16 的"删除读回 0 行"会出现"删了账号、行还在"。

    ★ 连接是**每次调用一个新对象**（sqlite3 的连接不可跨线程共享，FastAPI 的依赖会在线程池里跑）。
    父目录不存在时按需创建 —— `backend/data/`（运行时目录）不在版本库里，首次运行必须能自建。

    ★ **`check_same_thread=False`（2026-10-20 补）**：连接是**请求级**的（`api/deps.py` 的
      ``yield`` 用完即关），但 FastAPI 可能**在线程池里创建依赖、在事件循环里执行 async 端点**
      —— 两者不是同一个线程。sqlite3 默认禁止跨线程使用，症状是 W2 的 `POST /api/practice/grade`
      第一次被调用就 ``ProgrammingError``。本仓的连接**不跨请求共享**，因此关掉这条检查是安全的；
      它也是 W3 的异步答疑端点在同一个请求里写库的前提。
    """
    target = db_path() if path is None else Path(path)
    parent = target.parent
    if str(parent) not in ("", "."):
        parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=BUSY_TIMEOUT_MS / 1000, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    """建全部学生表、索引与唯一约束——**幂等**：连跑两次不报错、表数不变。

    ★ 全部语句都是 ``IF NOT EXISTS``：这是"唯一入口必须幂等"的实现形式 ——
      同一个入口既被"首次启动"调用、也被"每次请求"调用（:func:`initialize` 会缓存），
      若不幂等，第二次调用就成了"启动即崩"的 bug。
    """
    for statement in SCHEMA_SQL:
        conn.execute(statement)
    _ensure_qa_answer_nullable(conn)
    conn.commit()


def _ensure_qa_answer_nullable(conn: sqlite3.Connection) -> None:
    """把已发布的 `student_qa_log.answer` 从 `NOT NULL` 迁到可空。

    ★ 契约 `qa-log.schema.json` 明写 `answer` 可为 `null`（"问了就算数"：
      中途失败/断流也要留下一条流水）；W1 的建表把它写成了 `NOT NULL`，
      两者只能有一个成立。这里按"已发布列要改就走迁移"的纪律做一次**表重建**，
      保留既有行（新库建表时已是可空，不会走到重建分支）。
    """
    columns = conn.execute("PRAGMA table_info(student_qa_log)").fetchall()
    answer = next((row for row in columns if row["name"] == "answer"), None)
    if answer is None or int(answer["notnull"]) == 0:
        return
    conn.execute("ALTER TABLE student_qa_log RENAME TO student_qa_log_pre_nullable")
    conn.execute(
        """
        CREATE TABLE student_qa_log (
          qa_id      TEXT PRIMARY KEY,
          user_id    TEXT NOT NULL REFERENCES student_user(user_id) ON DELETE CASCADE,
          query      TEXT NOT NULL,
          answer     TEXT,
          provider   TEXT,
          model      TEXT,
          egress     TEXT NOT NULL CHECK (egress IN ('loopback','remote')),
          created_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        "INSERT INTO student_qa_log"
        " (qa_id, user_id, query, answer, provider, model, egress, created_at)"
        " SELECT qa_id, user_id, query, answer, provider, model, egress, created_at"
        " FROM student_qa_log_pre_nullable"
    )
    conn.execute("DROP TABLE student_qa_log_pre_nullable")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS ix_qa_user_created ON student_qa_log(user_id, created_at)"
    )


def initialize(path: "str | Path | None" = None) -> sqlite3.Connection:
    """**全仓唯一的建库入口**：``connect()`` + （每个库文件首次）``ensure_schema()``。

    三处共用它：`api/deps.py` 的请求依赖 · CLI（`scripts/manage_users.py`，W1 后续）· 用例。
    """
    target = db_path() if path is None else Path(path)
    conn = connect(target)
    key = str(target)
    if key not in _initialized:
        ensure_schema(conn)
        _initialized.add(key)
    return conn


def probe_readable(path: "str | Path | None" = None) -> bool:
    """健康探针：能开连接并**读一次** ⇒ ``True``；其余一律 ``False``（不抛）。

    ★ 它必须住在 `core/db.py` 而不是健康模块里：本文件已有 ``commit()``，符合门禁的
      「有 ``execute()`` 的文件必须有 ``commit()``」纪律（R-B）；把探针写进一个只读的模块
      会让那条静态规则误报 —— 而那条规则的值就在于"写库必须显式提交"。
    ★ 探针**不写业务行**：health 会被运维高频打，插入审计/业务数据等于让探针污染 L2。
      可写性由 :func:`initialize` 的建表/PRAGMA 与目录可写共同覆盖，不靠写一行假数据来证明。
    """
    try:
        conn = initialize(path)
        try:
            conn.execute("SELECT 1").fetchone()
        finally:
            conn.close()
    except (sqlite3.Error, OSError, ValueError):
        return False
    return True
