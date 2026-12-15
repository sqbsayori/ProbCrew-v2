#!/bin/sh
# S2 · 容器入口：只做"目录就绪 + 启动"，不建管理员、不灌演示数据。
# 运行用户是 probcrew（非 root）；/data 的属主由镜像预建目录 + 命名卷继承。
set -eu

DB_PATH="${PROBCREW_DB_PATH:-/data/probcrew.sqlite}"
LOG_DIR="${PROBCREW_LOG_DIR:-/data/logs}"
CORPUS_DIR="${PROBCREW_CORPUS_DIR:-/data/corpus}"
BACKUP_DIR="${PROBCREW_BACKUP_DIR:-/data/backups}"
LOCAL_DOCS_DIR="${PROBCREW_LOCAL_DOCS_DIR:-/data/local_docs}"
RAG_INDEX="${PROBCREW_RAG_INDEX_PATH:-/data/rag/index.sqlite}"
RAG_MANIFESTS="${PROBCREW_RAG_MANIFESTS_DIR:-/data/rag/manifests}"

if [ ! -d /data ]; then
  echo "[entrypoint] /data 不存在 —— 请用 compose 的命名卷挂载（不要用只读根文件系统）" >&2
  exit 1
fi

mkdir -p "$LOG_DIR" "$CORPUS_DIR" "$BACKUP_DIR" "$LOCAL_DOCS_DIR" "$RAG_MANIFESTS" "$(dirname "$RAG_INDEX")" "$(dirname "$DB_PATH")"

if [ ! -w "$(dirname "$DB_PATH")" ]; then
  echo "[entrypoint] $(dirname "$DB_PATH") 不可写 —— 命名卷属主应为 probcrew:probcrew" >&2
  exit 1
fi

exec python -m app.main
