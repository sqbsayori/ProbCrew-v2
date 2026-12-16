"""S2 部署产物的静态契约 —— 本机没有 Docker 时也能守住"可交付"的硬约束。

这些不是"容器冒烟"的替代：真正的 `docker compose up` 仍要在有 Docker 的机器上跑
（验收记录写进 `docs/交付完善计划.md` 的 S2）。这里只保证**镜像/编排不会把
密钥、L1 语料、多 worker、root 用户或临时目录带进交付物**。
"""
from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DEPLOY = REPO_ROOT / "deploy"


def _read(name: str) -> str:
    return (DEPLOY / name).read_text(encoding="utf-8")


def test_dockerfile_is_single_worker_non_root_and_has_healthcheck() -> None:
    text = _read("Dockerfile")

    assert "FROM python:3.11-slim" in text
    assert "USER probcrew" in text, "运行用户必须是非 root"
    assert "PORT=8000" in text, "main.py 读的是 PORT（生态变量），不是 PROBCREW_PORT"
    assert "WEB_CONCURRENCY=1" in text, "必须单 worker（app.main 会拒绝 >1）"
    assert "/api/health" in text and "HEALTHCHECK" in text
    assert "mkdir -p /data/logs /data/corpus /data/backups" in text
    assert "chown -R probcrew:probcrew /app /data" in text

    assert "COPY . ." not in text, "整目录 COPY 会把 .env / backend/data 带进镜像"
    assert "COPY backend/data" not in text and "COPY ./backend/data" not in text, "L2 库 / L1 语料不得进镜像"
    assert "deploy/entrypoint.sh" in text


def test_dockerignore_excludes_secrets_corpus_and_tests() -> None:
    text = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8")
    for pattern in (".env", ".env.*", "backend/data", "frontend/tests", ".git"):
        assert pattern in text, f".dockerignore 缺少 {pattern}"


def test_compose_pins_single_worker_volume_and_no_privileged_mode() -> None:
    compose = yaml.safe_load(_read("docker-compose.yml"))
    app = compose["services"]["app"]

    assert app["environment"]["WEB_CONCURRENCY"] == "1"
    assert app["environment"]["PROBCREW_DEPLOYMENT"] == "hosted", "反代暴露 8080 时不得用 single"
    assert app["environment"]["PROBCREW_DB_PATH"] == "/data/probcrew.sqlite"
    assert app["environment"]["PROBCREW_RAG_INDEX_PATH"] == "/data/rag/index.sqlite", "索引也必须落卷"
    assert app["environment"]["PROBCREW_RAG_WORKER_ENABLED"] == "0", "S2 不启后台索引线程（S3 再开）"
    assert "probcrew-data:/data" in app["volumes"], "L2 库必须落命名卷"
    assert app.get("privileged") is not True
    assert app.get("network_mode") != "host"
    assert "ALL" in app["cap_drop"]

    caddy = compose["services"]["caddy"]
    assert "8080:8080" in app["ports"], "8080 由 app 服务发布（Caddy 共享它的 netns）"
    assert caddy["network_mode"] == "service:app", "Caddy 必须与 app 共享 netns，HOST 才能保持回环"
    assert caddy["depends_on"]["app"]["condition"] == "service_healthy"
    assert "probcrew-data" in compose["volumes"]


def test_caddy_reverses_to_app_and_sets_basic_headers() -> None:
    text = _read("Caddyfile")
    assert ":8080" in text
    assert "reverse_proxy 127.0.0.1:8000" in text
    assert "X-Content-Type-Options" in text
    assert "X-Frame-Options" in text


def test_entrypoint_creates_volume_dirs_and_execs_app() -> None:
    text = _read("entrypoint.sh")
    assert "set -eu" in text
    assert "mkdir -p" in text
    assert "exec python -m app.main" in text
    assert "sudo" not in text
    assert "chown" not in text, "非 root 入口不应尝试 chown（属主由镜像 + 命名卷继承）"


def test_backup_cron_uses_the_backup_script_against_the_volume() -> None:
    text = _read("backup.cron")
    assert "backup.py backup" in text
    assert "--data-dir /data" in text
    assert "--content-dir /app/content" in text
