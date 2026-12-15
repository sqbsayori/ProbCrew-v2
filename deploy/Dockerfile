# ProbCrew v2 · 应用镜像（S2）
#
# 硬约束：
#   1. **单 worker**：WEB_CONCURRENCY=1（`app.main` 会拒绝 >1，见 main.py 头注释）；
#   2. **非 root**：运行用户 `probcrew`（UID 10001）；
#   3. **数据落 volume**：/data 由 compose 的命名卷挂载；镜像里预建目录并 chown，
#      Docker 首次挂载空命名卷时会继承这份属主（bind mount 不保证，故 compose 用 volume）；
#   4. **镜像不含密钥 / 不含 L1 语料**：.dockerignore 排除 `.env*` 与 `backend/data/`；
#   5. 前端同源托管：`frontend/` 一起进镜像（main.py 的 `mount("/")`）。
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    WEB_CONCURRENCY=1 \
    PYTHONPATH=/app/backend \
    PORT=8000 \
    PROBCREW_DEPLOYMENT=hosted \
    PROBCREW_CONTENT_DIR=/app/content \
    PROBCREW_DB_PATH=/data/probcrew.sqlite \
    PROBCREW_CORPUS_DIR=/data/corpus \
    PROBCREW_LOG_DIR=/data/logs \
    PROBCREW_LOCAL_DOCS_DIR=/data/local_docs \
    PROBCREW_RAG_INDEX_PATH=/data/rag/index.sqlite \
    PROBCREW_RAG_MANIFESTS_DIR=/data/rag/manifests \
    PROBCREW_RAG_WORKER_ENABLED=0

RUN groupadd --gid 10001 probcrew \
    && useradd --uid 10001 --gid probcrew --create-home --shell /usr/sbin/nologin probcrew

WORKDIR /app

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY --chown=probcrew:probcrew backend ./backend
COPY --chown=probcrew:probcrew content ./content
COPY --chown=probcrew:probcrew contracts ./contracts
COPY --chown=probcrew:probcrew frontend ./frontend
COPY --chown=probcrew:probcrew scripts/seed_demo.py scripts/manage_users.py scripts/backup.py ./scripts/
COPY --chown=probcrew:probcrew deploy/entrypoint.sh /usr/local/bin/entrypoint.sh

RUN chmod +x /usr/local/bin/entrypoint.sh \
    && mkdir -p /data/logs /data/corpus /data/backups /data/rag/manifests /data/local_docs \
    && chown -R probcrew:probcrew /app /data

USER probcrew

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"]

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
