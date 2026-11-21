"""本地文档的安全文件名与内容寻址 blob 存储。"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import uuid
from pathlib import Path

from app.rag.parsers import ALLOWED_EXTENSIONS

_UNSAFE = re.compile(r"[\x00-\x1f\x7f/\\:*?\"<>|]")


class BlobFailure(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def safe_filename(name: str) -> str:
    """保留单层文件名，拒绝路径穿越与空名。"""
    candidate = Path(str(name or "").replace("\\", "/")).name.strip()
    if not candidate or candidate in {".", ".."} or candidate != str(name or "").replace("\\", "/").strip():
        raise BlobFailure("unsafe_filename", "文件名必须是不含目录的单层名称")
    if len(candidate) > 180:
        raise BlobFailure("invalid_filename", "文件名不得超过 180 字符")
    if _UNSAFE.search(candidate):
        raise BlobFailure("invalid_filename", "文件名包含非法字符")
    if Path(candidate).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise BlobFailure("unsupported_extension", "仅支持 PDF、DOCX、Markdown、TXT、结构化 JSON")
    return candidate


def safe_relative_path(path: str) -> str:
    """规范化扫描目录中的相对路径，逐段拒绝穿越与保留字符。"""
    raw = str(path or "").replace("\\", "/").strip("/")
    parts = raw.split("/") if raw else []
    if not parts or any(part in {"", ".", ".."} for part in parts):
        raise BlobFailure("unsafe_filename", "文件相对路径不合法")
    safe_filename(parts[-1])
    for part in parts[:-1]:
        if len(part) > 80 or _UNSAFE.search(part):
            raise BlobFailure("invalid_filename", "目录名包含非法字符")
    return "/".join(parts)


def staging_path(root: Path) -> Path:
    directory = root / ".staging"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"upload-{uuid.uuid4().hex}.tmp"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def blob_relative_path(content_hash: str, filename: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{64}", content_hash):
        raise BlobFailure("invalid_hash", "内容哈希格式不合法")
    return f"blobs/{content_hash[:2]}/{content_hash}/{safe_filename(filename)}"


def commit_blob(root: Path, staged: Path, *, content_hash: str, filename: str) -> str:
    """把已流式写入的临时文件移到内容寻址位置；返回相对路径。"""
    relative = blob_relative_path(content_hash, filename)
    destination = (root / relative).resolve()
    root_resolved = root.resolve()
    if root_resolved not in destination.parents:
        raise BlobFailure("unsafe_path", "目标路径越出本地文档目录")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        staged.unlink(missing_ok=True)
    else:
        os.replace(staged, destination)
    return relative


def resolve_blob(root: Path, relative_path: str) -> Path:
    target = (root / relative_path).resolve()
    if root.resolve() not in target.parents or not target.is_file():
        raise BlobFailure("blob_missing", "原始文件不存在")
    return target


def remove_staging(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def hardlink_or_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        return
    try:
        os.link(source, destination)
    except OSError:
        shutil.copy2(source, destination)


__all__ = [
    "BlobFailure", "blob_relative_path", "commit_blob", "file_sha256",
    "hardlink_or_copy", "remove_staging", "resolve_blob", "safe_filename", "safe_relative_path",
    "staging_path",
]
