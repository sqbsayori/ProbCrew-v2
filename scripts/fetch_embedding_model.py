#!/usr/bin/env python3
"""D2 神经 embedding 模型离线准备脚本（只在评测前显式运行，不进入服务运行期）。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_DIR = REPO_ROOT / "backend" / "data" / "models" / "bge-small-zh-v1.5"
MODEL_ID = "BAAI/bge-small-zh-v1.5"
MODEL_REVISION = "7999e1d3359715c523056ef9478215996d62a620"
MODEL_LICENSE = "MIT"


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/fetch_embedding_model.py")
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL_DIR)
    parser.add_argument("--revision", default=MODEL_REVISION)
    args = parser.parse_args(argv)
    try:
        from huggingface_hub import snapshot_download

        path = snapshot_download(
            repo_id=MODEL_ID,
            revision=args.revision,
            local_dir=args.model_dir,
        )
    except (ImportError, OSError) as exc:
        print(f"[失败] {exc}")
        return 2
    print(f"model={MODEL_ID} revision={args.revision} license={MODEL_LICENSE} path={path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
