"""本地 dense embedding providers。

- ``hash``：纯标准库的确定性基线与运行期默认，无模型权重；
- ``bge-small-zh-v1.5``：可选的本地中文语义模型，只在显式选择时懒加载。

模型权重位于 Git 忽略的 ``backend/data/models/``。运行期不下载模型；下载与固定 revision 由离线
准备脚本负责。
"""
from __future__ import annotations

import hashlib
import math
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Sequence

DIMENSION = 384
MODEL_ID = "hash-char-v1"
NEURAL_PROVIDER = "bge-small-zh-v1.5"
NEURAL_MODEL_ID = "BAAI/bge-small-zh-v1.5"
NEURAL_REVISION = "7999e1d3359715c523056ef9478215996d62a620"
NEURAL_QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："
PROVIDERS = ("hash", NEURAL_PROVIDER)
MODEL_DIR_ENV = "PROBCREW_EMBEDDING_MODEL_DIR"
_DEFAULT_NEURAL_DIR = Path(__file__).resolve().parents[2] / "data" / "models" / NEURAL_PROVIDER
_ASCII_WORD = re.compile(r"[a-z0-9]+")
_CJK_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")


def _features(text: str) -> "list[str]":
    lowered = text.lower()
    features = _ASCII_WORD.findall(lowered)
    for run in _CJK_RUN.findall(lowered):
        features.extend(run[i : i + 2] for i in range(len(run) - 1))
        features.extend(run[i : i + 3] for i in range(len(run) - 2))
    return features


def _bucket(feature: str) -> "tuple[int, float]":
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    value = int.from_bytes(digest, "big")
    sign = 1.0 if value & 1 else -1.0
    return (value >> 1) % DIMENSION, sign


def embed_text(text: str) -> "tuple[float, ...]":
    """返回 L2 归一化后的稠密向量；空文本返回全零向量。"""
    vector = [0.0] * DIMENSION
    counts: "dict[str, int]" = {}
    for feature in _features(text):
        counts[feature] = counts.get(feature, 0) + 1
    for feature, count in counts.items():
        index, sign = _bucket(feature)
        vector[index] += sign * (1.0 + math.log(count))
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        return tuple(vector)
    return tuple(value / norm for value in vector)


def embedding_model_id(provider: str = "hash") -> str:
    """返回可写入审计与评测报告的固定模型标识。"""
    if provider == "hash":
        return MODEL_ID
    if provider == NEURAL_PROVIDER:
        return f"{NEURAL_MODEL_ID}@{NEURAL_REVISION}"
    raise ValueError(f"未知 embedding provider：{provider}")


def neural_model_dir() -> Path:
    """返回本地模型目录；可用环境变量覆盖，但运行期绝不会自动下载。"""
    override = os.environ.get(MODEL_DIR_ENV, "").strip()
    return Path(override) if override else _DEFAULT_NEURAL_DIR


@lru_cache(maxsize=2)
def _load_neural_model(model_dir: str):
    """懒加载 sentence-transformers；导入与模型加载都不进入 hash 路径。"""
    if not Path(model_dir).is_dir():
        raise FileNotFoundError(f"本地 embedding 模型不存在：{model_dir}")
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_dir, device="cpu")


def _encode_neural(texts: Sequence[str], *, query: bool) -> "tuple[tuple[float, ...], ...]":
    model = _load_neural_model(str(neural_model_dir()))
    prepared = [NEURAL_QUERY_INSTRUCTION + text for text in texts] if query else list(texts)
    encoded = model.encode(
        prepared,
        normalize_embeddings=True,
        show_progress_bar=False,
        batch_size=32,
        convert_to_numpy=True,
    )
    return tuple(tuple(float(value) for value in row) for row in encoded)


@lru_cache(maxsize=16)
def _embed_documents_cached(texts: "tuple[str, ...]", provider: str) -> "tuple[tuple[float, ...], ...]":
    if provider == NEURAL_PROVIDER:
        return _encode_neural(texts, query=False)
    return tuple(embed_text(text) for text in texts)


def embed_texts(
    texts: Sequence[str],
    *,
    provider: str = "hash",
    query: bool = False,
) -> "tuple[tuple[float, ...], ...]":
    """批量编码；hash 逐条确定性计算，神经模型按文档集合缓存。"""
    if provider not in PROVIDERS:
        raise ValueError(f"未知 embedding provider：{provider}")
    if provider == NEURAL_PROVIDER and query:
        return _encode_neural(texts, query=True)
    return _embed_documents_cached(tuple(texts), provider)


def cosine(left: "tuple[float, ...]", right: "tuple[float, ...]") -> float:
    if len(left) != len(right):
        raise ValueError("向量维度不一致")
    return sum(a * b for a, b in zip(left, right))


__all__ = [
    "DIMENSION",
    "MODEL_DIR_ENV",
    "MODEL_ID",
    "NEURAL_MODEL_ID",
    "NEURAL_PROVIDER",
    "NEURAL_QUERY_INSTRUCTION",
    "NEURAL_REVISION",
    "PROVIDERS",
    "cosine",
    "embed_text",
    "embed_texts",
    "embedding_model_id",
    "neural_model_dir",
]
