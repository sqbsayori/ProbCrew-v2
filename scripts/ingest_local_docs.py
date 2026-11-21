#!/usr/bin/env python3
"""固定目录扫描 → 内容寻址 blob → 持久索引任务。"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import mimetypes
import sys
from dataclasses import replace
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import load_settings  # noqa: E402
from app.rag import blobstore, indexer, repository  # noqa: E402
from app.rag.parsers import ALLOWED_EXTENSIONS  # noqa: E402


def _source_files(source: Path, includes: "list[str]", excludes: "list[str]") -> "list[Path]":
    paths = []
    for path in sorted(source.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in ALLOWED_EXTENSIONS:
            continue
        relative = path.relative_to(source).as_posix()
        if includes and not any(fnmatch.fnmatch(relative, pattern) or fnmatch.fnmatch(path.name, pattern) for pattern in includes):
            continue
        if excludes and any(fnmatch.fnmatch(relative, pattern) or fnmatch.fnmatch(path.name, pattern) for pattern in excludes):
            continue
        paths.append(path)
    return paths


def _register(path: Path, source: Path, settings, actor: str, display_name: "str | None") -> "dict[str, object]":
    relative = blobstore.safe_relative_path(path.relative_to(source).as_posix())
    content_hash = blobstore.file_sha256(path)
    blob_relative = blobstore.blob_relative_path(content_hash, path.name)
    blobstore.hardlink_or_copy(path, settings.local_docs_dir / blob_relative)
    root_hash = hashlib.sha256(str(source.resolve()).encode("utf-8")).hexdigest()[:12]
    conn = repository.initialize(settings)
    try:
        return repository.register_scan(
            conn, path=path, source_root=f"scan-{root_hash}", content_hash=content_hash,
            blob_rel_path=blob_relative,
            mime_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
            actor_id=actor, relative_path=relative, display_name=display_name,
        )
    finally:
        conn.close()


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(description="扫描本地 PDF/DOCX/Markdown/TXT 并建立 RAG SQLite 索引")
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--rights-confirmed", action="store_true", required=True)
    parser.add_argument("--actor", default="cli")
    parser.add_argument("--provider", default="")
    parser.add_argument("--queue-only", action="store_true")
    parser.add_argument("--include", action="append", default=[], help="只纳入匹配的文件名或相对路径")
    parser.add_argument("--exclude", action="append", default=[], help="排除匹配的文件名或相对路径")
    parser.add_argument("--display-name", default="", help="单文件导入时显示名称")
    args = parser.parse_args(argv)
    source = Path(args.source_dir).resolve()
    if not source.is_dir():
        print(f"[失败] 目录不存在：{source}")
        return 2
    settings = load_settings()
    if args.provider:
        settings = replace(settings, rag_embedding_provider=args.provider)
    selected = _source_files(source, args.include, args.exclude)
    if args.display_name and len(selected) != 1:
        print("[失败] --display-name 只可用于单文件导入")
        return 2
    accepted = []
    rejected = []
    for path in selected:
        try:
            accepted.append(_register(path, source, settings, args.actor, args.display_name or None))
        except (OSError, ValueError) as exc:
            rejected.append({"path": str(path), "reason": str(exc)})
    processed = 0
    if not args.queue_only:
        while indexer.process_next(settings):
            processed += 1
    print(f"登记 {len(accepted)}，拒绝 {len(rejected)}，同步处理任务 {processed}；索引成功后需在管理端发布")
    for item in rejected:
        print(f"  - {item['path']}：{item['reason']}")
    return 1 if rejected else 0


if __name__ == "__main__":
    raise SystemExit(main())
