"""确定性本地 dense 向量基线（无外网、无模型权重）。

将中文 bigram/trigram 与英文数字词哈希到固定维度并归一化。它不是神经语义模型，但提供与 BM25
不同的“稠密相似度”通道，使 D2 的索引、RRF、消融和 provider 边界先可运行。未来替换为本地模型时，
只改本模块的 `embed_text`，上层 dense/hybrid 检索不变。
"""
from __future__ import annotations

import hashlib
import math
import re

DIMENSION = 384
MODEL_ID = "hash-char-v1"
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


def cosine(left: "tuple[float, ...]", right: "tuple[float, ...]") -> float:
    if len(left) != len(right):
        raise ValueError("向量维度不一致")
    return sum(a * b for a, b in zip(left, right))


__all__ = ["DIMENSION", "MODEL_ID", "cosine", "embed_text"]
