#!/usr/bin/env python3
"""`scripts/self_check.py` —— 每次开发完成后的**固定自查**。

它回答一个问题：**这个分支现在能不能交给别人看？**
依次检查（任一项失败 ⇒ 退出码 1）：

1. **分支纪律**：不在 `main` 上开发；分支包含 `origin/main`（不是从旧提交长出来的）；
2. **工作区卫生**：不出现 `.env` / `*.sqlite` / 临时日志等不该进仓的东西（只警告）；
3. **门禁**：`bash scripts/verify.sh`（与 CI 同一个入口）；
4. **后端**：`python -m pytest -q backend/tests`；
5. **前端**：`node --test frontend/tests/*.test.js`（显式文件列表，Windows 上不能传目录）。

用法
----
    python scripts/self_check.py
    python scripts/self_check.py --skip-gate     # 只想快速跑测试时

★ 与 `scripts/verify.sh` 的分工：`verify.sh` 是**内容门禁**；本脚本是**交付前自查**，
  多了分支/工作区/前端测试三件事，且不会替代 `verify.sh`。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(cmd: list[str], *, env: "dict[str, str] | None" = None, encoding: str = "utf-8"):
    return subprocess.run(
        cmd,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding=encoding,
        errors="replace",
        env=env,
        timeout=600,
    )


def _git(*args: str):
    return _run(["git", *args])


def _find_bash() -> "str | None":
    """Windows 下 `Get-Command bash` 会命中 WSL 的 system32\\bash.exe（不可用），
    因此优先 Git for Windows 的 bash，并允许 `PROBCREW_BASH` 覆盖。"""
    override = os.environ.get("PROBCREW_BASH")
    if override and Path(override).exists():
        return override
    candidates: list[Path] = []
    if os.name == "nt":
        exec_path = _git("--exec-path").stdout.strip()
        if exec_path:
            candidates.append(Path(exec_path).parents[2] / "bin" / "bash.exe")
        candidates.append(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe")
    found = shutil.which("bash")
    if found and not (os.name == "nt" and "system32" in found.lower()):
        candidates.append(Path(found))
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def check_branch() -> "tuple[bool, str]":
    branch = _git("branch", "--show-current").stdout.strip()
    if not branch:
        return False, "detached HEAD —— 请在一个主题分支上工作"
    if branch == "main":
        return False, "当前在 main 上 —— 本仓规则是一人一分支"
    ancestor = _git("merge-base", "--is-ancestor", "origin/main", "HEAD")
    if ancestor.returncode != 0:
        return False, f"{branch} 不包含 origin/main —— 请先 rebase/merge 最新 main"
    return True, f"{branch}（包含 origin/main）"


def check_worktree() -> "tuple[bool, str]":
    status = _git("status", "--porcelain", "-uall").stdout.splitlines()
    dirty = len(status)
    suspicious = [
        line for line in status
        if line.endswith((".sqlite", ".sqlite-wal", ".sqlite-shm")) or "/.env" in line or line.endswith(" .env")
    ]
    if suspicious:
        return False, "工作区出现不该进仓的文件：" + "; ".join(suspicious[:5])
    return True, f"{dirty} 个未提交变更（开发中正常；提交前复核）"


def check_gate() -> "tuple[bool, str]":
    bash = _find_bash()
    if not bash:
        return False, "找不到可用的 bash（可设 PROBCREW_BASH 指向 Git Bash）"
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    result = _run([bash, "scripts/verify.sh"], env=env)
    if result.returncode != 0:
        tail = "\n".join((result.stdout or result.stderr).splitlines()[-8:])
        return False, "verify.sh 失败：\n" + tail
    summary = next((ln for ln in (result.stdout or "").splitlines() if "汇总" in ln), "verify.sh 通过")
    return True, summary.strip()


def check_backend() -> "tuple[bool, str]":
    env = dict(os.environ)
    # Windows 陷阱：父进程若设 PYTHONIOENCODING=utf-8，manage_users 子进程会输出 UTF-8，
    # 而父进程按 GBK 解码 ⇒ 假失败。这里显式移除，交给平台默认。
    env.pop("PYTHONIOENCODING", None)
    env.pop("PYTHONUTF8", None)
    result = _run([sys.executable, "-m", "pytest", "-q", "backend/tests"], env=env, encoding="utf-8")
    if result.returncode != 0:
        tail = "\n".join((result.stdout or "").splitlines()[-8:])
        return False, "pytest 失败：\n" + tail
    summary = next((ln for ln in (result.stdout or "").splitlines() if "passed" in ln), "pytest 通过")
    return True, summary.strip()


def check_frontend() -> "tuple[bool, str]":
    files = sorted(str(p) for p in (ROOT / "frontend" / "tests").glob("*.test.js"))
    if not files:
        return True, "没有前端测试文件（跳过）"
    result = _run(["node", "--test", *files])
    if result.returncode != 0:
        tail = "\n".join((result.stdout or result.stderr).splitlines()[-8:])
        return False, "前端测试失败：\n" + tail
    summary = next((ln for ln in (result.stdout or "").splitlines() if ln.startswith("ℹ pass")), "前端测试通过")
    return True, f"{len(files)} 个文件 · {summary.strip()}"


def main() -> int:
    ap = argparse.ArgumentParser(description="开发完成后的固定自查")
    ap.add_argument("--skip-gate", action="store_true", help="跳过 scripts/verify.sh（只跑测试）")
    args = ap.parse_args()

    # Windows 控制台/重定向默认 GBK，`✔` 之类字符会直接抛 UnicodeEncodeError。
    # 因此输出只用 ASCII 标记；这里再把 stdout 尽量切到 UTF-8 以显示中文。
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass

    checks = [("分支纪律", check_branch), ("工作区卫生", check_worktree)]
    if not args.skip_gate:
        checks.append(("官方门禁", check_gate))
    checks.extend([("后端测试", check_backend), ("前端测试", check_frontend)])

    print("=" * 68, flush=True)
    print("  ProbCrew v2 · 开发后固定自查", flush=True)
    print("=" * 68, flush=True)
    failures = 0
    for label, fn in checks:
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        print(f"  [{'PASS' if ok else 'FAIL'}] {label:<8} {detail}", flush=True)
        if not ok:
            failures += 1

    print("-" * 68, flush=True)
    if failures:
        print(f"  [FAIL] {failures} 项未通过 —— 修完再提交/开 PR", flush=True)
        return 1
    print("  [PASS] 全部通过 —— 可以提交/开 PR", flush=True)
    return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
