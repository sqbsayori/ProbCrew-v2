#!/usr/bin/env python3
"""`scripts/backup.py` —— 备份与恢复（N19）· 架构与集成 · 阶段门 B 第 9 项演练 ②③。

唯一权威（本脚本不重述口径，只落实现）：
- 位置 / 内容 / 取法 / 恢复读回 → `docs/03 §8.3`
- 演练节奏（首次恢复 · 每两周 · schema/`content_rev` 变更后追加）→ `docs/06 §6` 演练②③
- 验收四条（落本地 / L2 + rev 快照 / 恢复读回 / 失败可观测）→ `docs/01 §6` N19
- 新鲜度字段形状 → `contracts/registry.schema.json` v1.2 的 `backup` 分支

用法：:

    python scripts/backup.py backup  [--data-dir backend/data] [--content-dir content]
    python scripts/backup.py restore [--data-dir backend/data]

★ 三条纪律：
1. **WAL 下不得文件级 `cp`** —— 一律 `sqlite3.Connection.backup()` 取一致快照（N19 验收②）。
2. **失败可观测** —— 每次运行写 `backend/data/backups/last_backup.json` 并落一条只含 ID 与动作
   的审计日志（R-O，经 `app.core.logging.log_action`；失败也记，绝不静默）。
3. **不伪造成功**（N2）—— 找不到 `*.sqlite` 时如实记 `failed`，而不是假装备份了空库。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

#: 让 `from app.core.logging import …` 成立（与 backend/tests/conftest.py 同一手法）。
REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.logging import log_action, setup_logging  # noqa: E402
from app.identity.tombstones import TOMBSTONE_FILENAME, replay  # noqa: E402
from app.learning.store import delete_user_data  # noqa: E402

#: N19 验收③ 要逐表读回的四个学生表（`docs/03 §8.3` · `docs/02 §3.x`）。
STUDENT_TABLES = ("student_user", "student_attempt", "student_mastery", "student_hint_log")

#: `last_backup.json` 的时间戳格式（契约 `backup.last_success_at` 的 pattern 是 ``…Z``）。
_TS_FMT = "%Y-%m-%dT%H:%M:%SZ"
#: 备份文件名后缀（可字典序排序，便于 restore 找最新一批）。
_FILE_TS_FMT = "%Y%m%dT%H%M%SZ"
#: 后缀的定宽（`%Y%m%dT%H%M%SZ` = 16 位）—— restore 按**宽度**反解文件名，不按 `-` 切
#: （库名若含连字符，`rsplit` 会切错）。
_STAMP_WIDTH = len(datetime.now(timezone.utc).strftime(_FILE_TS_FMT))

#: 备份保留期（`docs/01` N19 · 删除边界）：超过 7 天的旧批次可清理。
BACKUP_RETENTION_DAYS = 7


def _now() -> str:
    return datetime.now(timezone.utc).strftime(_TS_FMT)


def _read_last(backups_dir: Path) -> dict:
    """读 `last_backup.json`；不存在 = 还没排过（`never`）。"""
    path = backups_dir / "last_backup.json"
    if not path.exists():
        return {"last_success_at": None, "last_result": "never", "last_failure_at": None}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_last(backups_dir: Path, *, success: bool) -> None:
    """写新鲜度状态：成功只动 `last_success_at`，失败只动 `last_failure_at`（`failed` ≠ `never`）。"""
    backups_dir.mkdir(parents=True, exist_ok=True)
    previous = _read_last(backups_dir)
    now = _now()
    record = {
        "last_success_at": now if success else previous.get("last_success_at"),
        "last_result": "ok" if success else "failed",
        "last_failure_at": None if success else now,
    }
    (backups_dir / "last_backup.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _snapshot_sqlite(src: Path, dest: Path) -> None:
    """WAL 下的一致快照：`Connection.backup()`，不是文件级 `cp`（`docs/03 §8.3`）。"""
    source = sqlite3.connect(str(src))
    try:
        target = sqlite3.connect(str(dest))
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()


def _table_rows(conn: sqlite3.Connection, table: str) -> int:
    """逐表读回行数；表不存在返回 -1（「没读」与「读到 0 行」必须长得不一样）。"""
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    except sqlite3.OperationalError:
        return -1


def _stamp(path: Path) -> str:
    """从备份文件名取定宽时间戳后缀（`<库名>-<stamp>.sqlite`）。"""
    return path.stem[-_STAMP_WIDTH:]


def _stamp_time(stamp: str) -> "datetime | None":
    """解析备份批次时间戳；无法解析的文件不参与轮转，避免误删未知文件。"""
    try:
        return datetime.strptime(stamp, _FILE_TS_FMT).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _batch_files(backups_dir: Path) -> "list[Path]":
    """同一备份批次可包含 SQLite、墓碑、MANIFEST 与 RAG 原文目录。"""
    paths: "set[Path]" = set()
    for pattern in ("*-*.sqlite", "tombstones-*.jsonl", "manifest-rev-*.json", "rag-assets-*"):
        paths.update(backups_dir.glob(pattern))
    return sorted(paths)


def _rotate_backups(
    backups_dir: Path,
    *,
    now: "datetime | None" = None,
    protect_stamp: "str | None" = None,
) -> "list[Path]":
    """删除超过保留期的整批备份；最新（或显式保护的）批次永不删。"""
    current = now or datetime.now(timezone.utc)
    cutoff = current - timedelta(days=BACKUP_RETENTION_DAYS)
    candidates = [(path, _stamp(path)) for path in _batch_files(backups_dir)]
    valid_stamps = [stamp for _, stamp in candidates if _stamp_time(stamp) is not None]
    protected = protect_stamp or (max(valid_stamps) if valid_stamps else None)
    removed: "list[Path]" = []
    for path, stamp in candidates:
        stamp_time = _stamp_time(stamp)
        if stamp_time is None or stamp == protected or stamp_time >= cutoff:
            continue
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
        removed.append(path)
    return removed


def _dbname(path: Path) -> str:
    """从备份文件名取库名（去掉 `-` 与定宽时间戳；库名可含连字符）。"""
    return path.stem[: -(1 + _STAMP_WIDTH)]


def _snapshot_tree(source: Path, destination: Path, *, prefer_link: bool = True) -> None:
    """RAG 原文与 manifest 快照；备份优先硬链接，恢复必须复制。"""
    if not source.is_dir():
        return
    destination.mkdir(parents=True, exist_ok=True)
    for item in source.rglob("*"):
        if not item.is_file():
            continue
        target = destination / item.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            continue
        if prefer_link:
            try:
                os.link(item, target)
                continue
            except OSError:
                pass
        shutil.copy2(item, target)


def run_backup(data_dir: Path, content_dir: Path) -> int:
    setup_logging(data_dir / "logs")
    backups_dir = data_dir / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime(_FILE_TS_FMT)

    db_files = sorted(data_dir.glob("*.sqlite"))
    rag_index = data_dir / "rag" / "index.sqlite"
    if rag_index.is_file():
        db_files.append(rag_index)
    if not db_files:
        _write_last(backups_dir, success=False)
        log_action("backup", status="failed", reason="no_db")
        print("[失败] 没有可备份的 *.sqlite（L2 学生库尚未产出，属 W1–W4）—— 如实记 failed，不伪造成功")
        return 1

    for db in db_files:
        name = "rag-index" if db == rag_index else db.stem
        _snapshot_sqlite(db, backups_dir / f"{name}-{stamp}.sqlite")

    rag_assets = backups_dir / f"rag-assets-{stamp}"
    _snapshot_tree(data_dir / "local_docs", rag_assets / "local_docs")
    _snapshot_tree(data_dir / "rag" / "manifests", rag_assets / "manifests")

    # ★ 墓碑必须在 DB 快照之后复制：若备份期间发生删除，后复制的墓碑仍能覆盖
    #   刚写入快照的旧数据；换机恢复只有备份目录时，这个快照是唯一的删除依据。
    tombstone_source = data_dir / TOMBSTONE_FILENAME
    if tombstone_source.exists():
        try:
            shutil.copy2(tombstone_source, backups_dir / f"tombstones-{stamp}.jsonl")
        except OSError as exc:
            _write_last(backups_dir, success=False)
            log_action("backup", status="failed", reason="tombstone_copy_failed")
            print(f"[失败] 墓碑快照复制失败：{exc}")
            return 1

    rev = None
    manifest = content_dir / "MANIFEST.json"
    if manifest.exists():
        rev = json.loads(manifest.read_text(encoding="utf-8")).get("content_rev")
    if rev is not None:
        (backups_dir / f"manifest-rev-{stamp}.json").write_text(
            json.dumps({"content_rev": rev}, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    try:
        removed = _rotate_backups(backups_dir, protect_stamp=stamp)
    except OSError as exc:
        _write_last(backups_dir, success=False)
        log_action("backup", status="failed", reason="rotation_failed")
        print(f"[失败] 备份已生成，但旧批次轮转失败：{exc}")
        return 1

    _write_last(backups_dir, success=True)
    log_action("backup", status="ok")
    print(
        f"[成功] 备份 {len(db_files)} 个库到 {backups_dir}（content_rev={rev}；"
        f"清理旧批次文件 {len(removed)} 个）"
    )
    return 0


def run_restore(data_dir: Path) -> int:
    setup_logging(data_dir / "logs")
    backups_dir = data_dir / "backups"
    backups = sorted(backups_dir.glob("*-*.sqlite")) if backups_dir.exists() else []
    if not backups:
        log_action("restore", status="failed", reason="no_backup")
        print("[失败] 没有可恢复的备份 —— 先跑一次 `backup`")
        return 1

    # 取文件名时间戳最新的一批（同一时刻的多个库是一组）。
    latest = max(_stamp(p) for p in backups)
    batch = [p for p in backups if _stamp(p) == latest]

    for backup_file in batch:
        name = _dbname(backup_file)
        live = data_dir / "rag" / "index.sqlite" if name == "rag-index" else data_dir / f"{name}.sqlite"
        _snapshot_sqlite(backup_file, live)

    rag_assets = backups_dir / f"rag-assets-{latest}"
    if rag_assets.is_dir():
        _snapshot_tree(rag_assets / "local_docs", data_dir / "local_docs", prefer_link=False)
        _snapshot_tree(rag_assets / "manifests", data_dir / "rag" / "manifests", prefer_link=False)

    # ★ **重放删除墓碑**（`docs/02 §1.4` 的 2026-11-08 裁定 · `docs/06 §15.3 B2.3`）：
    #   备份是"某时刻的快照"，它会把删除之后的行带回来 ⇒ 恢复完必须按墓碑再删一遍，
    #   否则"已删除账号在恢复后仍不可登录、学习数据仍为 0"这条判据就不成立。
    #   ★ 墓碑是旁挂文件（`identity/tombstones.py`），**不在**被恢复的 `*.sqlite` 里 —— 这正是它不被回滚的原因。
    #   ★ `purge` 由本脚本注入：`identity/` 的依赖白名单不许它 import `learning/`。
    replayed: "dict[str, int]" = {"tombstones": 0, "applied": 0, "missing": 0}
    counts: dict[str, int] = {}
    for db in sorted(data_dir.glob("*.sqlite")):
        conn = sqlite3.connect(str(db))
        # 重放用的存储层按 `row["n"]` 读回（`learning.store.count_user_rows`），因此这里要开 Row 工厂。
        conn.row_factory = sqlite3.Row
        try:
            replayed = replay(conn, purge=delete_user_data, paths=[backups_dir])
            for table in STUDENT_TABLES:
                counts[table] = _table_rows(conn, table)
        finally:
            conn.close()

    log_action("restore", status="ok", reason=f"tombstones={replayed['tombstones']}")
    print(
        f"[成功] 恢复 {len(batch)} 个库；墓碑重放（{replayed['tombstones']} 条："
        f"清零 {replayed['applied']} 个账号 / 库中已无 {replayed['missing']} 个）；"
        f"逐表读回（-1 = 表不存在）：{counts}"
    )
    return 0


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(
        prog="scripts/backup.py",
        description="N19 备份与恢复（sqlite3 一致快照 · 新鲜度 · R-O 日志）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    backup = sub.add_parser("backup", help="备份 L2 的 *.sqlite + MANIFEST rev 快照")
    backup.add_argument("--data-dir", default=str(REPO_ROOT / "backend" / "data"))
    backup.add_argument("--content-dir", default=str(REPO_ROOT / "content"))

    restore = sub.add_parser("restore", help="从最近一批备份恢复，并逐表读回四张学生表")
    restore.add_argument("--data-dir", default=str(REPO_ROOT / "backend" / "data"))

    args = parser.parse_args(argv)
    if args.command == "backup":
        return run_backup(Path(args.data_dir), Path(args.content_dir))
    return run_restore(Path(args.data_dir))


if __name__ == "__main__":
    sys.exit(main())
