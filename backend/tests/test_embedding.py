from __future__ import annotations

import math

from app.tools.embedding import DIMENSION, cosine, embed_text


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
