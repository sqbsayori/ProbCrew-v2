"""管理上传的流式落盘与登记。"""
from __future__ import annotations

import mimetypes
from typing import Any

from starlette.datastructures import UploadFile

from app.core.config import Settings
from app.rag import blobstore, repository, worker


async def store_upload(upload: UploadFile, *, settings: Settings, actor_id: str) -> "dict[str, Any]":
    filename = blobstore.safe_filename(upload.filename or "")
    staged = blobstore.staging_path(settings.local_docs_dir)
    size = 0
    try:
        with staged.open("wb") as target:
            while block := await upload.read(1024 * 1024):
                size += len(block)
                if size > settings.rag_upload_max_bytes:
                    raise ValueError("单个文件超过上传大小上限")
                target.write(block)
        content_hash = blobstore.file_sha256(staged)
        relative = blobstore.commit_blob(
            settings.local_docs_dir, staged, content_hash=content_hash, filename=filename
        )
        conn = repository.initialize(settings)
        try:
            result = repository.register_upload(
                conn,
                filename=filename,
                content_hash=content_hash,
                blob_rel_path=relative,
                file_size=size,
                mime_type=upload.content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream",
                actor_id=actor_id,
            )
        finally:
            conn.close()
        result.update({"filename": filename, "file_size": size, "content_hash": content_hash})
        worker.wake()
        return result
    finally:
        blobstore.remove_staging(staged)
        await upload.close()


__all__ = ["store_upload"]
