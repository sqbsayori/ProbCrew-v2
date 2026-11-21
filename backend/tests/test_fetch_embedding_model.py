from __future__ import annotations

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_embedding_model_fetch_script_is_pinned() -> None:
    path = REPO_ROOT / "scripts" / "fetch_embedding_model.py"
    spec = importlib.util.spec_from_file_location("fetch_embedding_model_under_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.MODEL_ID == "BAAI/bge-small-zh-v1.5"
    assert module.MODEL_REVISION == "7999e1d3359715c523056ef9478215996d62a620"
    assert module.MODEL_LICENSE == "MIT"
    assert module.DEFAULT_MODEL_DIR == REPO_ROOT / "backend" / "data" / "models" / "bge-small-zh-v1.5"
