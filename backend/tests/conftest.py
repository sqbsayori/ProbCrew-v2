"""`backend/tests/` 的**入口与命名约定** —— 卡 1 · W0a 第 ⑤ 步（依赖边 ②）。

归属：`docs/05 §3` 明确"测试入口与配置（`conftest.py` / pytest 配置一类）**不属于任何被测模块
⇒ 归架构与集成**"；其余测试文件按被测模块归属，**文件名与被测模块同名**
（`test_domain.py` ↔ `app/domain/`）。

本文件只做一件事：**把 `backend/` 放进 `sys.path`**，让 `from app… import …` 在
**任何工作目录**下都能成立 —— `docs/03 §8.4` 第 5 步的命令是
`python -m pytest -q backend/tests`（**仓库根**执行），而 CI 也是从仓库根跑的。

★ 历史：`backend/tests/test_domain.py` 里那段临时 `sys.path` 引导（模块二作者注明的"待卡1 的
conftest 就绪后删除"）在本文件落地后**已可删除**；删不删由该文件的归属域（后端与数据）决定，
本文件不代改别人的文件 —— 留着也不冲突（重复 insert 同一路径是无害的）。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

#: `backend/` —— `app` 包的父目录。
BACKEND_DIR = Path(__file__).resolve().parents[1]

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# 测试默认不启动后台线程、不加载本地神经模型；需要验证 RAG 全链路的用例显式覆盖。
os.environ.setdefault("PROBCREW_RAG_WORKER_ENABLED", "0")
os.environ.setdefault("PROBCREW_RAG_EMBEDDING_PROVIDER", "hash")


@pytest.fixture()
def course_corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """为 API 用例提供可入库的最小课程语料，避免依赖本机 backend/data/corpus。"""
    corpus = tmp_path / "course-corpus"
    corpus.mkdir()
    (corpus / "probnote-c03-n001.md").write_text(
        "---\n"
        "cite_id: probnote-c03-n001\n"
        "title: 第3章 数字特征\n"
        "chapter: 3\n"
        "license: CC-BY-4.0\n"
        "source_url: https://example.invalid/probnote-c03-n001\n"
        "section: 协方差与贝叶斯公式\n"
        "source_rev: test-rev\n"
        "---\n\n"
        "协方差为零时，随机变量和差的方差等于各自方差之和。\n"
        "贝叶斯公式描述后验概率。\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PROBCREW_CORPUS_DIR", str(corpus))
    return corpus
