#!/usr/bin/env python3
"""根据当前已发布课程索引生成知识点到 chunk 的持久路由。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import load_settings  # noqa: E402
from app.rag import concept_map  # noqa: E402


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(description="生成知识点 concept→chunk 路由")
    parser.add_argument("--source", choices=("local", "legacy", "hybrid"), default="local")
    args = parser.parse_args(argv)
    manifest = concept_map.build_concept_map(load_settings(), source=args.source)
    print(json.dumps({
        "source": manifest["source"],
        "index_revision": manifest["index_revision"],
        "mapped": len(manifest["concepts"]) - len(manifest["unmapped"]),
        "total": len(manifest["concepts"]),
        "unmapped": manifest["unmapped"],
        "path": str(concept_map.map_path(load_settings())),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
