"""DAG 只读遍历 —— 纯函数，不读文件、不访问数据库。"""
from __future__ import annotations

from collections import deque
from typing import Any, Mapping, Sequence

__all__ = [
    "chapter_summary",
    "direct_dependents",
    "direct_prerequisites",
    "index_nodes",
    "prerequisite_distances",
    "transitive_prerequisites",
]


def index_nodes(nodes: Sequence[Mapping[str, Any]]) -> "dict[str, dict[str, Any]]":
    """把 DAG 节点按 ``kc_id`` 建索引；重复或缺失 ID 直接拒绝。"""
    indexed: "dict[str, dict[str, Any]]" = {}
    for node in nodes:
        kc_id = str(node.get("kc_id") or "")
        if not kc_id:
            raise ValueError("DAG 节点缺少 kc_id")
        if kc_id in indexed:
            raise ValueError(f"DAG 节点重复: {kc_id}")
        indexed[kc_id] = dict(node)
    return indexed


def direct_prerequisites(nodes: Sequence[Mapping[str, Any]], kc_id: str) -> "list[dict[str, Any]]":
    """返回直接前置节点，按稳定顺序排序。"""
    indexed = index_nodes(nodes)
    if kc_id not in indexed:
        raise KeyError(kc_id)
    wanted = {str(item) for item in indexed[kc_id].get("depends_on", [])}
    return [indexed[item] for item in sorted(wanted) if item in indexed]


def prerequisite_distances(
    nodes: Sequence[Mapping[str, Any]], kc_id: str
) -> "dict[str, int]":
    """返回所有传递前置到当前节点的最短距离；不包含当前节点。"""
    indexed = index_nodes(nodes)
    if kc_id not in indexed:
        raise KeyError(kc_id)
    distances: "dict[str, int]" = {}
    queue: "deque[tuple[str, int]]" = deque((str(dep), 1) for dep in indexed[kc_id].get("depends_on", []))
    while queue:
        current, distance = queue.popleft()
        if current not in indexed:
            continue
        previous = distances.get(current)
        if previous is not None and previous <= distance:
            continue
        distances[current] = distance
        for dependency in indexed[current].get("depends_on", []):
            queue.append((str(dependency), distance + 1))
    return distances


def transitive_prerequisites(
    nodes: Sequence[Mapping[str, Any]], kc_id: str
) -> "list[dict[str, Any]]":
    """返回传递前置，按距离、``kc_id`` 排序。"""
    indexed = index_nodes(nodes)
    distances = prerequisite_distances(nodes, kc_id)
    return [
        {**indexed[node_id], "distance": distances[node_id]}
        for node_id in sorted(distances, key=lambda item: (distances[item], item))
    ]


def direct_dependents(nodes: Sequence[Mapping[str, Any]], kc_id: str) -> "list[dict[str, Any]]":
    """返回直接依赖当前节点的后继，按 ``kc_id`` 排序。"""
    indexed = index_nodes(nodes)
    if kc_id not in indexed:
        raise KeyError(kc_id)
    return [
        indexed[node_id]
        for node_id in sorted(indexed)
        if kc_id in {str(item) for item in indexed[node_id].get("depends_on", [])}
    ]


def chapter_summary(nodes: Sequence[Mapping[str, Any]]) -> "list[dict[str, Any]]":
    """按章节汇总节点数，章节升序。"""
    counts: "dict[int, int]" = {}
    for node in nodes:
        chapter = int(node.get("chapter", 0))
        counts[chapter] = counts.get(chapter, 0) + 1
    return [
        {"chapter": chapter, "node_count": counts[chapter]}
        for chapter in sorted(counts)
    ]