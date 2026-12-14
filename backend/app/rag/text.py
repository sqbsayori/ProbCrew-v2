"""RAG 文本切词：中文 bigram + 英文数字词。"""
from __future__ import annotations

import re

ASCII_WORD = re.compile(r"[a-z0-9]+")
CJK_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")


def tokenize(text: str) -> "list[str]":
    lowered = text.lower()
    tokens = ASCII_WORD.findall(lowered)
    for run in CJK_RUN.findall(lowered):
        tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


__all__ = ["tokenize"]
