# deploy/ · 单机交付（S2）

## 一条命令起服务

```bash
docker compose -f deploy/docker-compose.yml up -d --build
curl http://127.0.0.1:8080/api/health
```

首次启动后建一个可登录用户（二选一）：

```bash
# 演示学生（会造作答/提示/问答；只用于演示库）
docker compose -f deploy/docker-compose.yml exec app \
  python scripts/seed_demo.py --password demo-123456 --count 20

# 或只建管理员（密码从标准输入读，不写进镜像）
docker compose -f deploy/docker-compose.yml exec app \
  python scripts/manage_users.py create-admin --username admin
```

## 数据在哪

| 内容 | 容器路径 | 宿主 |
|---|---|---|
| L2 学生库 | `/data/probcrew.sqlite` | 命名卷 `probcrew-data` |
| 日志 | `/data/logs` | 同上 |
| L1 语料缓存 | `/data/corpus` | 同上 |
| RAG 索引 / 清单 | `/data/rag` | 同上 |
| 本地文档 | `/data/local_docs` | 同上 |
| 备份 | `/data/backups` | 同上 |

> ★ 默认 `PROBCREW_RAG_WORKER_ENABLED=0`（S2 只保证起服务）；S3 建好独立知识库后再打开。

```bash
docker compose -f deploy/docker-compose.yml restart app   # 数据仍在
docker compose -f deploy/docker-compose.yml down          # 保留卷
docker compose -f deploy/docker-compose.yml down -v       # 连卷一起删（干净重建）
```

## 网络与安全

- **app 仍只监听 `127.0.0.1:8000`**（`docs/03 §8.5` 的硬约束：HOST 保持回环）。
- Caddy 用 `network_mode: service:app` **共享 app 的 netns**，监听 `:8080` 并反代
  `127.0.0.1:8000`；所以 `8080` 由 app 服务发布。**不要把 app 改成 `0.0.0.0`**。
- 单 worker（`WEB_CONCURRENCY=1`）、非 root（`probcrew`）、`no-new-privileges`、`cap_drop: ALL`。
- compose **固定 `PROBCREW_DEPLOYMENT=hosted`**：Caddy 会把服务暴露到 8080，若用 `single`
  会把 loopback 端点随反代放出去。单机形态请不经 Caddy、直接在本机跑 app。
- 镜像不含 `.env` / `backend/data`（`.dockerignore`）；密钥只走请求头，不进镜像。

## 备份

```bash
docker compose -f deploy/docker-compose.yml exec -T app \
  python scripts/backup.py backup --data-dir /data --content-dir /app/content
```

定时：把 `deploy/backup.cron` 装到宿主 `/etc/cron.d/`，并把 `/srv/probcrew` 改成实际仓路径。

## 公网

当前 Caddyfile **只做 HTTP 本地演示**（`:8080` + `auto_https off`）。公网部署时：

1. 把 `:8080` 换成域名；
2. 删掉 `auto_https off`（让 Caddy 自动签发证书）；
3. 确认 `PROBCREW_DEPLOYMENT=hosted`（缺省）；
4. 按 `docs/03 §8.5` 的六条信任边界逐条复核后再暴露。

> ★ 本目录的容器冒烟需在装有 Docker 的机器执行；本机（Windows）没有 Docker，
>   静态契约由 `backend/tests/test_deploy_assets.py` 守住，运行验收记录回写
>   `docs/交付完善计划.md` 的 S2。
