from __future__ import annotations

import math

from app.tools.embedding import (
    DIMENSION,
    NEURAL_PROVIDER,
    NEURAL_REVISION,
    cosine,
    embed_text,
    embedding_model_id,
    neural_model_dir,
)


def test_hashing_embedding_is_deterministic_and_normalized() -> None:
    first = embed_text("贝叶斯公式与后验概率")
    second = embed_text("贝叶斯公式与后验概率")
    assert first == second
    assert len(first) == DIMENSION
    assert math.isclose(sum(value * value for value in first), 1.0, rel_tol=1e-9)
    assert cosine(first, second) > 0.99


def test_empty_text_is_a_zero_vector() -> None:
    vector = embed_text("")
    assert len(vector) == DIMENSION
    assert all(value == 0.0 for value in vector)


def test_embedding_provider_ids_are_fixed_and_reproducible() -> None:
    assert embedding_model_id("hash") == "hash-char-v1"
    assert embedding_model_id(NEURAL_PROVIDER) == f"BAAI/bge-small-zh-v1.5@{NEURAL_REVISION}"
    assert neural_model_dir().name == "bge-small-zh-v1.5"
