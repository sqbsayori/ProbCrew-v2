"""``tools/`` 的用例 —— 与被测模块同名（``docs/05 §3``）。

判据对照：

- **R-K**：全仓唯一的运行期出网口是 ``tools/llm.py``（本文件末的 AST 断言）；
- **R-L**：出网载荷白名单 —— 断言方式是**看构造出来的 body**（构造即白名单）；
- **R-Q ②③**：``ok`` 来自真实执行结果（禁止硬编码 ``true``）；工具失败必须进事件流；
- **``docs/02 §4.2.1`` 六条**：端点信任边界的**逐条负样本**（规则 1–6）；
- **``docs/02 §6.3``**：上游状态 → 四类 ``code`` 的映射（401/403 **绝不复用** 401 ``unauthenticated``）。
- **S2（``docs/06 §4`` 第 11 项）**：两个验证手段 —— ``check`` 形状**过契约**、
  解析失败 ⇒ 未执行（**不是**不通过）、不可信表达式**不入 ``eval``**、``sympy`` 不得进 ``graph/``。

★ 假 provider 的形态是**替换 ``llm._TRANSPORT``**（R-L 的"假 provider 抓载荷"要有落点）；
产品路径里**没有任何 mock**（N2 · ``docs/02 §4.2.1``）。
"""
from __future__ import annotations

import ast
import importlib.util
import json
import time
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from app.core.errors import ERROR_CODES
from app.graph.nodes import solve
from app.graph.events import FrameSink
from app.graph.runner import FrameCollector
from app.graph.state import NodeContext
from app.tools import (
    CITE_UNAVAILABLE,
    INVALID_REQUEST,
    INVALID_RESPONSE,
    MODEL_CODES,
    MODEL_KEY_INVALID,
    MODEL_KEY_MISSING,
    MODEL_QUOTA_EXCEEDED,
    MODEL_UNREACHABLE,
    PARSE_ERROR,
    TIMEOUT,
    llm,
    retrieval,
    symbolic_equivalence,
    sympy_recompute,
)
from app.tools import expression as expression_guard
from app.tools.endpoint import (
    PROVIDER_IDS,
    EndpointRejection,
    egress_of,
    validate_endpoint,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
APP_DIR = BACKEND_DIR / "app"

#: 出网 / 套接字类依赖 —— 只允许出现在 ``tools/llm.py``（R-K）。
EGRESS_LIBS = {"httpx", "requests", "urllib", "socket", "aiohttp", "http"}
ALLOWED_EGRESS_FILE = APP_DIR / "tools" / "llm.py"


def imported_roots(path: Path) -> set[str]:
    """静态取出一个文件 import 的模块根名（AST，不执行）。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return {name.split(".")[0] for name in modules}


def remote_endpoint(**overrides: Any) -> dict[str, Any]:
    """一个合法的**远程**端点（规则 1–3 都过）。"""
    endpoint = {
        "provider": "deepseek",
        "model": "deepseek-chat",
        "base_url": "https://api.deepseek.com/v1",
    }
    endpoint.update(overrides)
    return endpoint


def loopback_endpoint() -> dict[str, Any]:
    return {
        "provider": "custom",
        "model": "local-qwen",
        "base_url": "http://127.0.0.1:11434/v1",
    }


class FakeTransport:
    """假 provider：记下请求、返回预置响应（R-L 的抓载荷落点）。"""

    def __init__(self, status: int = 200, body: "bytes | None" = None) -> None:
        self.status = status
        self.body = body if body is not None else json.dumps(
            {"model": "deepseek-chat", "choices": [{"message": {"content": "答案是 0.0833"}}]}
        ).encode("utf-8")
        self.requests: list[llm.ModelRequest] = []

    def __call__(self, request: llm.ModelRequest, *, timeout_s: float, max_bytes: int):
        self.requests.append(request)
        return llm.TransportResponse(status=self.status, body=self.body)


# --------------------------------------------------------------------------- #
# 与契约对齐（防两处漂移）
# --------------------------------------------------------------------------- #
def test_provider_ids_match_the_chat_contract() -> None:
    contract = json.loads((REPO_ROOT / "contracts" / "chat.schema.json").read_text(encoding="utf-8"))
    assert list(PROVIDER_IDS) == contract["definitions"]["providerId"]["enum"]


def test_model_codes_are_error_codes_defined_in_core() -> None:
    # 四类 code 必须取自 `app.core.errors` 的枚举 —— 不自造字符串（`docs/02 §6.3`）。
    assert set(MODEL_CODES) <= set(ERROR_CODES)


# --------------------------------------------------------------------------- #
# docs/02 §4.2.1 六条 —— 负样本逐条
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "endpoint, rule_fragment",
    [
        # 规则 1：预置供应商白名单
        (remote_endpoint(provider="openai"), "规则1"),
        # 结构：契约之外的多余字段（additionalProperties: false）
        ({**remote_endpoint(), "extra": 1}, "结构"),
        # 规则 5：R-A 的上界（base_url 2048 · model 128）
        (remote_endpoint(base_url="https://api.deepseek.com/" + "a" * 2100), "规则5"),
        (remote_endpoint(model="m" * 200), "规则5"),
        # 规则 3 的字符集：model 不得含控制字符 / 路径分隔符
        (remote_endpoint(model="deepseek/chat"), "规则3"),
        (remote_endpoint(model="deep\x00seek"), "规则3"),
        # 规则 3：强制 https（非本机端点）
        (remote_endpoint(base_url="http://api.deepseek.com/v1"), "规则3"),
        # 规则 3：内网 / 云元数据地址（只挡 loopback 不够）
        (remote_endpoint(base_url="https://10.0.0.5/v1"), "规则3"),
        (remote_endpoint(base_url="https://192.168.1.10/v1"), "规则3"),
        (remote_endpoint(base_url="https://172.16.5.5/v1"), "规则3"),
        (remote_endpoint(base_url="https://169.254.169.254/latest/meta-data"), "规则3"),
        (remote_endpoint(base_url="https://metadata.google.internal/v1"), "规则3"),
        (remote_endpoint(base_url="https://0.0.0.0/v1"), "规则3"),
        # 规则 2：loopback 例外只在显式勾选时生效
        (loopback_endpoint(), "规则2"),
        # R-M 第 ⑤ 面：不得带 userinfo（凭据不进 URL）
        (remote_endpoint(base_url="https://user:pw@api.deepseek.com/v1"), "规则2/3"),
    ],
)
def test_endpoint_rejections(endpoint: dict[str, Any], rule_fragment: str) -> None:
    with pytest.raises(EndpointRejection) as excinfo:
        validate_endpoint(endpoint)
    assert rule_fragment in excinfo.value.rule
    # 规则 6：对外合并成 model_unreachable，且 __str__ 不带 host / IP
    assert excinfo.value.reason == MODEL_UNREACHABLE
    assert "api.deepseek.com" not in str(excinfo.value)
    assert "169.254.169.254" not in str(excinfo.value)


def test_remote_endpoint_is_accepted_and_marked_remote() -> None:
    config = validate_endpoint(remote_endpoint())
    assert config.egress == "remote"
    assert egress_of(config) == "remote"
    assert (config.host, config.port, config.scheme) == ("api.deepseek.com", 443, "https")


def test_loopback_endpoint_needs_the_explicit_switch() -> None:
    config = validate_endpoint(loopback_endpoint(), allow_loopback=True)
    assert config.egress == "loopback"
    assert (config.host, config.port, config.scheme) == ("127.0.0.1", 11434, "http")
    # ★ 规则 2 的开关是**显式参数**：默认关闭 ⇒ 同一个端点必须被拒（上面已断言）。


# --------------------------------------------------------------------------- #
# 工具入口：失败原因（R-Q ②③）
# --------------------------------------------------------------------------- #
def test_llm_without_credentials_is_not_ok() -> None:
    result = llm.call_model([{"role": "user", "content": "1+1=?"}])
    assert result.ok is False
    assert result.reason == MODEL_KEY_MISSING


def test_remote_endpoint_with_empty_credential_is_missing_key() -> None:
    # P1 的空串**只在 loopback 端点**合法；远程端点给空串 ⇒ 仍按"未配置凭据"处理。
    result = llm.call_model(
        [{"role": "user", "content": "1+1=?"}], endpoint=remote_endpoint(), credential=""
    )
    assert (result.ok, result.reason) == (False, MODEL_KEY_MISSING)


def test_bad_endpoint_is_unreachable_not_a_crash() -> None:
    result = llm.call_model(
        [{"role": "user", "content": "1+1=?"}], endpoint=remote_endpoint(provider="openai"), credential="k"
    )
    assert (result.ok, result.reason) == (False, MODEL_UNREACHABLE)


def test_malformed_messages_are_invalid_request() -> None:
    result = llm.call_model([{"role": "tool", "content": "x"}], endpoint=remote_endpoint(), credential="k")
    assert (result.ok, result.reason) == (False, INVALID_REQUEST)


def test_context_sized_message_is_allowed() -> None:
    content = "长上下文" * 3000
    request = llm.build_request(
        [{"role": "user", "content": content}],
        endpoint=validate_endpoint(remote_endpoint()),
        credential="k",
    )
    payload = json.loads(request.body.decode("utf-8"))
    assert payload["messages"][0]["content"] == content


def test_stream_forwards_reasoning_and_answer_separately(monkeypatch) -> None:
    seen: "dict[str, list[str]]" = {"reasoning": [], "delta": []}

    def transport(_request, *, timeout_s, max_bytes, on_delta, on_reasoning=None):
        assert timeout_s > 0 and max_bytes > 0
        assert callable(on_reasoning)
        on_reasoning("先确认条件。")
        on_delta("最终答案。")

    monkeypatch.setattr(llm, "_STREAM_TRANSPORT", transport)
    result = llm.call_model_stream(
        [{"role": "user", "content": "hi"}],
        endpoint=validate_endpoint(remote_endpoint()),
        credential="k",
        on_delta=seen["delta"].append,
        on_reasoning=seen["reasoning"].append,
    )
    assert result.ok is True
    assert seen == {"reasoning": ["先确认条件。"], "delta": ["最终答案。"]}
    assert result.value["text"] == "最终答案。"


def test_stream_http_429_maps_to_quota_exceeded(monkeypatch) -> None:
    import urllib.error

    def reject(*_args, **_kwargs):
        raise urllib.error.HTTPError("https://api.deepseek.com/v1/chat/completions", 429, "Too Many Requests", {}, None)

    monkeypatch.setattr(llm, "_STREAM_TRANSPORT", reject)
    result = llm.call_model_stream(
        [{"role": "user", "content": "hi"}],
        endpoint=validate_endpoint(remote_endpoint()),
        credential="k",
    )
    assert (result.ok, result.reason) == (False, MODEL_QUOTA_EXCEEDED)


# --------------------------------------------------------------------------- #
# 纯函数层：载荷白名单（R-L）与凭据不出现在 body / repr（R-M）
# --------------------------------------------------------------------------- #
def test_build_request_body_carries_only_the_whitelisted_fields() -> None:
    config = validate_endpoint(remote_endpoint())
    request = llm.build_request(
        [{"role": "user", "content": "这道贝叶斯题怎么算？"}], endpoint=config, credential="sk-test"
    )
    payload = json.loads(request.body.decode("utf-8"))
    assert set(payload) == {"model", "messages", "stream"}  # ★ 构造即白名单
    assert [set(item) for item in payload["messages"]] == [{"role", "content"}]
    assert request.url.endswith("/v1/chat/completions")


def test_credential_goes_to_the_header_only_and_never_to_repr() -> None:
    config = validate_endpoint(remote_endpoint())
    request = llm.build_request([{"role": "user", "content": "hi"}], endpoint=config, credential="sk-secret-xyz")
    assert request.headers["Authorization"] == "Bearer sk-secret-xyz"
    assert b"sk-secret-xyz" not in request.body
    assert "sk-secret-xyz" not in repr(request)
    assert "sk-secret-xyz" not in str(request)


def test_payload_guard_rejects_forbidden_keys() -> None:
    # 主防线是"构造即白名单"；这条守的是**兜底断言**本身（R-L 的反向禁止清单）。
    with pytest.raises(llm.PayloadRejected):
        llm._assert_payload_allowed({"messages": [{"user_id": "u_1"}]})  # noqa: SLF001
    with pytest.raises(llm.PayloadRejected):
        llm._assert_payload_allowed({"context": {"text": "x"}, "mastery": {"kc": 1}})  # noqa: SLF001


# --------------------------------------------------------------------------- #
# 传输层：四码映射 · 解析后检查 · 响应体上界
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "status, expected",
    [
        (401, MODEL_KEY_INVALID),
        (403, MODEL_KEY_INVALID),
        (402, MODEL_QUOTA_EXCEEDED),
        (429, MODEL_QUOTA_EXCEEDED),
        (500, MODEL_UNREACHABLE),
        (302, MODEL_UNREACHABLE),  # 规则 4：不跟重定向 ⇒ 3xx 也是"不可达"
    ],
)
def test_upstream_status_maps_to_codes(status: int, expected: str, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeTransport(status=status, body=b"{}")
    monkeypatch.setattr(llm, "_TRANSPORT", fake)
    result = llm.call_model(
        [{"role": "user", "content": "hi"}], endpoint=remote_endpoint(), credential="sk-test"
    )
    assert (result.ok, result.reason) == (False, expected)
    assert len(fake.requests) == 1  # 真的发了一次（不是提前返回）


def test_successful_call_returns_text_via_the_fake_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeTransport()
    monkeypatch.setattr(llm, "_TRANSPORT", fake)
    result = llm.call_model(
        [{"role": "user", "content": "这道贝叶斯题怎么算？"}], endpoint=remote_endpoint(), credential="sk-test"
    )
    assert (result.ok, result.value["text"]) == (True, "答案是 0.0833")
    # ★ 抓载荷：提问原文在 body 里、凭据只在头里（R-L · R-M 第 ⑦ 面）
    body = fake.requests[0].body.decode("utf-8")
    assert "贝叶斯" in body
    assert "sk-test" not in body


def test_2xx_without_choices_is_invalid_response(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "_TRANSPORT", FakeTransport(body=b'{"model": "x"}'))
    result = llm.call_model(
        [{"role": "user", "content": "hi"}], endpoint=remote_endpoint(), credential="sk-test"
    )
    assert (result.ok, result.reason) == (False, INVALID_RESPONSE)


def test_resolved_private_address_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    # 规则 3 的**解析后**一半：主机名本身合法（是 https 域名），但解析到 10/8 ⇒ 拒。
    fake_infos = [(2, 1, 6, "", ("10.0.0.5", 443))]
    monkeypatch.setattr(llm.socket, "getaddrinfo", lambda *args, **kwargs: fake_infos)
    request = llm.build_request(
        [{"role": "user", "content": "hi"}],
        endpoint=validate_endpoint(remote_endpoint()),
        credential="sk-test",
    )
    assert llm.send(request).reason == MODEL_UNREACHABLE


def test_resolved_loopback_is_allowed_only_for_loopback_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_infos = [(2, 1, 6, "", ("127.0.0.1", 11434))]
    monkeypatch.setattr(llm.socket, "getaddrinfo", lambda *args, **kwargs: fake_infos)
    # P1（本机端点）：loopback 是**预期**结果 ⇒ 不拒
    llm._assert_resolution_allowed("127.0.0.1", 11434, loopback_ok=True)  # noqa: SLF001
    # 远程端点解析到 loopback ⇒ 拒（规则 2/3：那是服务器自己的 loopback）
    with pytest.raises(llm.EgressRejected):
        llm._assert_resolution_allowed("api.deepseek.com", 443, loopback_ok=False)  # noqa: SLF001


class _FakeResponse:
    """最小可用的 `urlopen` 响应替身（只用到 read / 上下文管理）。"""

    status = 200

    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self, size: int = -1) -> bytes:
        return self._body if size is None or size < 0 else self._body[:size]

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False


class _FakeOpener:
    def __init__(self, response: _FakeResponse) -> None:
        self._response = response

    def open(self, request: Any, timeout: "float | None" = None) -> _FakeResponse:
        return self._response


def test_urllib_stream_transport_parses_reasoning_content(monkeypatch: pytest.MonkeyPatch) -> None:
    class SSEResponse:
        status = 200

        def __init__(self) -> None:
            self.lines = [
                'data: {"choices":[{"delta":{"reasoning_content":"先分析"}}]}\n\n'.encode('utf-8'),
                'data: {"choices":[{"delta":{"content":"最终答案"}}]}\n\n'.encode('utf-8'),
                b'data: [DONE]\n\n',
            ]

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def __iter__(self):
            return iter(self.lines)

    class Opener:
        def open(self, _request, timeout=None):
            return SSEResponse()

    monkeypatch.setattr(llm.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])
    monkeypatch.setattr(llm.urllib.request, "build_opener", lambda *a, **k: Opener())
    request = llm.build_request(
        [{"role": "user", "content": "hi"}],
        endpoint=validate_endpoint(remote_endpoint()),
        credential="sk-test",
        stream=True,
    )
    reasoning: "list[str]" = []
    answer: "list[str]" = []
    llm._urllib_stream_transport(
        request, timeout_s=1.0, max_bytes=1024,
        on_delta=answer.append, on_reasoning=reasoning.append,
    )
    assert reasoning == ["先分析"]
    assert answer == ["最终答案"]


def test_response_over_the_byte_cap_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    # 规则 5 的"响应体上界"在 `_urllib_transport` 里：读 max_bytes+1，超了就拒。
    monkeypatch.setattr(llm.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])
    monkeypatch.setattr(llm.urllib.request, "build_opener", lambda *a, **k: _FakeOpener(_FakeResponse(b"x" * 10)))
    request = llm.build_request(
        [{"role": "user", "content": "hi"}],
        endpoint=validate_endpoint(remote_endpoint()),
        credential="sk-test",
    )
    with pytest.raises(llm.EgressRejected):
        llm._urllib_transport(request, timeout_s=1.0, max_bytes=4)  # noqa: SLF001
    assert llm.send(request, max_bytes=4).reason == MODEL_UNREACHABLE  # 经 send 则合并成不可达


# --------------------------------------------------------------------------- #
# 其余工具与依赖方向
# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
# T1 · 本地语料检索（W4 —— 计划 §4.7① 写死的口径：BM25 + 中文 bigram）
# --------------------------------------------------------------------------- #
#: 一份合法语料的 front matter（**六件**；形状权威 `docs/02 §1.3`）。
CORPUS_FRONT_MATTER = """---
cite_id: {cite_id}
title: {title}
chapter: {chapter}
license: {license_name}
source_url: https://example.invalid/{cite_id}
fetched_at: 2026-10-10
source_kind: {source_kind}
---

{body}
"""


def write_section(
    root: Path,
    *,
    body: str,
    slug: str = "corpus",
    chapter: int = 1,
    section: int = 1,
    cite_id: "str | None" = None,
    title: str = "第 1 章 古典概型",
    license_name: str = "CC0-1.0",
    source_kind: str = "note",
) -> Path:
    """按 `docs/02 §1.3` 的落点与形状写一节语料 —— ★ 语料**不入仓**，所以用例自己造。"""
    path = root / slug / f"ch{chapter:02d}" / f"sec{section:02d}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        CORPUS_FRONT_MATTER.format(
            cite_id=cite_id or f"{slug}-{chapter:02d}-{section:02d}",
            title=title,
            chapter=chapter,
            license_name=license_name,
            source_kind=source_kind,
            body=body,
        ),
        encoding="utf-8",
    )
    return path


def test_retrieval_hits_carry_a_cite_id(tmp_path: Path) -> None:
    """★ F10 的正面路径：命中必须带 **`cite_id`**（不是自由文本的"出处"）。"""
    write_section(
        tmp_path,
        slug="probstats",
        chapter=3,
        section=1,
        body="条件概率描述已知证据时事件发生的可能性。",
        title="第 3 章 条件概率",
    )
    write_section(tmp_path, slug="probstats", chapter=1, section=1, body="古典概型要求基本事件等可能。")

    result = retrieval.search("条件概率", corpus_dir=tmp_path)

    assert result.ok is True
    hits = result.value["hits"]
    assert [hit["cite_id"] for hit in hits] == ["probstats-03-01"]
    assert hits[0]["chapter"] == 3
    assert hits[0]["title"] == "第 3 章 条件概率"
    assert hits[0]["section"] == "第 3 章 条件概率"
    assert hits[0]["source_url"].startswith("https://example.invalid/")
    assert hits[0]["content"] == "条件概率描述已知证据时事件发生的可能性。"
    assert hits[0]["score"] > 0
    assert "条件概率描述" in hits[0]["snippet"]
    assert "cite_id" not in hits[0]["snippet"]  # ★ snippet 只见正文，front matter 不进去
    assert hits[0]["source_kind"] == "note"
    assert hits[0]["license"] == "CC0-1.0"


def test_knowledge_profile_prefers_note_when_texts_are_equal(tmp_path: Path) -> None:
    body = "重期望公式说明条件数学期望的复合结构。"
    write_section(tmp_path, slug="note", chapter=2, section=1, body=body, source_kind="note")
    write_section(tmp_path, slug="exercise", chapter=2, section=1, body=body, source_kind="exercise")

    result = retrieval.search(
        "重期望公式", corpus_dir=tmp_path, mode="bm25", profile="knowledge"
    )

    assert result.ok is True
    assert result.value["hits"][0]["cite_id"] == "note-02-01"


def test_retrieval_breaks_ties_by_cite_id(tmp_path: Path) -> None:
    """同一份语料每次同一顺序（并列按 `cite_id` 升序）—— 不然用例与演示都不可复现。"""
    body = "贝叶斯公式把先验与证据接起来。"
    write_section(tmp_path, slug="corpus", chapter=2, section=1, body=body)
    write_section(tmp_path, slug="corpus", chapter=1, section=1, body=body)

    result = retrieval.search("贝叶斯公式", corpus_dir=tmp_path)

    assert [hit["cite_id"] for hit in result.value["hits"]] == ["corpus-01-01", "corpus-02-01"]


def test_retrieval_clamps_limit(tmp_path: Path) -> None:
    for index in range(1, 4):
        write_section(tmp_path, slug="corpus", chapter=1, section=index, body="全概率公式把互斥情形拆开。")

    assert len(retrieval.search("全概率公式", corpus_dir=tmp_path, limit=0).value["hits"]) == 1
    assert len(retrieval.search("全概率公式", corpus_dir=tmp_path, limit=99).value["hits"]) == 3


@pytest.mark.parametrize("query", ["", "   ", None, 7])
def test_retrieval_treats_a_bad_query_as_not_executed(query: Any, tmp_path: Path) -> None:
    """空 / 非字符串 ⇒ `parse_error`（"未执行，不是不通过"，与 `tools/expression.py` 同口径）。"""
    result = retrieval.search(query, corpus_dir=tmp_path)

    assert result.ok is False
    assert result.reason == PARSE_ERROR


def test_retrieval_degrades_when_the_corpus_is_missing(tmp_path: Path) -> None:
    result = retrieval.search("条件概率", corpus_dir=tmp_path / "missing")

    assert result.ok is False
    assert result.reason == CITE_UNAVAILABLE  # ★ F10：如实说"出处暂不可用"，不编章节号


def test_retrieval_degrades_when_no_section_is_usable(tmp_path: Path) -> None:
    """缺 front matter · 许可不在白名单 —— 两种都让该节**不可用**（不是"警告后照用"）。"""
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "sec01.md").write_text("没有 front matter 的正文。", encoding="utf-8")
    write_section(
        tmp_path,
        slug="bad",
        chapter=1,
        section=2,
        body="许可不在白名单里。",
        license_name="CC-BY-NC-4.0",
    )

    result = retrieval.search("许可", corpus_dir=tmp_path)

    assert result.ok is False
    assert result.reason == CITE_UNAVAILABLE


def test_retrieval_degrades_when_nothing_matches(tmp_path: Path) -> None:
    write_section(tmp_path, slug="corpus", chapter=1, section=1, body="条件概率描述已知证据时的可能性。")

    result = retrieval.search("傅里叶变换", corpus_dir=tmp_path)

    assert result.ok is False
    assert result.reason == CITE_UNAVAILABLE


def test_retrieval_rejects_a_single_bigram_false_positive(tmp_path: Path) -> None:
    write_section(tmp_path, slug="corpus", chapter=3, section=1, body="可测变换与随机变量函数。")

    result = retrieval.search("傅里叶变换", corpus_dir=tmp_path)

    assert result.ok is False
    assert result.reason == CITE_UNAVAILABLE


def test_retrieval_rewrites_known_lecture_aliases(tmp_path: Path) -> None:
    write_section(
        tmp_path,
        slug="notes",
        chapter=2,
        section=1,
        body="Bayes 公式把先验与证据连接起来；大数律讨论频率稳定性。",
    )

    bayes = retrieval.search("贝叶斯公式", corpus_dir=tmp_path)
    law = retrieval.search("大数定律", corpus_dir=tmp_path)

    assert bayes.ok is True and bayes.value["hits"][0]["cite_id"] == "notes-02-01"
    assert law.ok is True and law.value["hits"][0]["cite_id"] == "notes-02-01"


def test_query_rewrite_preserves_chinese_and_appends_symbol_aliases() -> None:
    rewritten = retrieval.rewrite_query("协方差为零时随机变量和差的方差")

    assert "协方差" in rewritten
    assert "方差" in rewritten
    assert "Cov" in rewritten
    assert "Var" in rewritten
    assert "协Var" not in rewritten


def test_query_rewrite_expands_full_book_aliases() -> None:
    assert "边缘分布" in retrieval.rewrite_query("已知联合分布如何求其中一个变量的分布")
    assert "bootstrap" in retrieval.rewrite_query("不假定总体分布，用重采样估计统计量")
    assert "自回归滑动平均模型" in retrieval.rewrite_query("教材哪一节讲 ARMA 模型")
    assert "方差" in retrieval.rewrite_query("随机变量偏离均值的平方的期望")


def test_strong_concept_rule_can_bypass_coverage_but_generic_variance_cannot(tmp_path: Path) -> None:
    write_section(
        tmp_path,
        slug="notes",
        chapter=5,
        section=1,
        body=r"若 $\operatorname{Cov}(X,Y)=0$, 则 $\operatorname{Var}(X\pm Y)=\operatorname{Var}(X)+\operatorname{Var}(Y)$.",
    )

    concept = retrieval.search("协方差为零时随机变量和差的方差", corpus_dir=tmp_path)
    generic = retrieval.search("蒙特卡洛积分方差缩减", corpus_dir=tmp_path)

    assert concept.ok is True
    assert concept.value["hits"][0]["cite_id"] == "notes-05-01"
    assert generic.ok is False
    assert generic.reason == CITE_UNAVAILABLE


def test_adjacent_chunks_share_weak_retrieval_context(tmp_path: Path) -> None:
    write_section(
        tmp_path,
        slug="question",
        chapter=3,
        section=1,
        body="设点随机落在半径为 R 的圆周上，求落点横坐标的概率密度。",
        title="第3章笔记",
    )
    write_section(
        tmp_path,
        slug="answer",
        chapter=3,
        section=1,
        body="由上一步得到 f(x) 的最终表达式。",
        title="第3章笔记",
    )

    result = retrieval.search("圆周上的随机点横坐标", corpus_dir=tmp_path, limit=5)
    cite_ids = [hit["cite_id"] for hit in result.value["hits"]]

    assert "question-03-01" in cite_ids
    assert "answer-03-01" in cite_ids


def test_dense_and_hybrid_modes_return_evidence_with_mode_metadata(tmp_path: Path) -> None:
    write_section(tmp_path, slug="notes", chapter=2, section=1, body="Bayes 公式与后验概率。")
    dense = retrieval.search("贝叶斯公式", corpus_dir=tmp_path, mode="dense")
    hybrid = retrieval.search("贝叶斯公式", corpus_dir=tmp_path, mode="hybrid")
    assert dense.ok is True and dense.value["retrieval_mode"] == "dense"
    assert hybrid.ok is True and hybrid.value["retrieval_mode"] == "hybrid"
    assert hybrid.value["embedding_model"] == retrieval.EMBEDDING_MODEL
    assert hybrid.value["embedding_provider"] == "hash"
    assert hybrid.value["hits"][0]["content"].startswith("Bayes 公式")
    adaptive = retrieval.search("贝叶斯公式", corpus_dir=tmp_path, mode="adaptive")
    assert adaptive.ok is True and adaptive.value["retrieval_mode"] == "adaptive"


def test_retrieval_rejects_an_unknown_mode(tmp_path: Path) -> None:
    write_section(tmp_path, slug="notes", chapter=1, section=1, body="条件概率。")
    result = retrieval.search("条件概率", corpus_dir=tmp_path, mode="neural")
    assert result.ok is False
    assert result.reason == PARSE_ERROR


def test_retrieval_rejects_an_unknown_embedding_provider(tmp_path: Path) -> None:
    write_section(tmp_path, slug="notes", chapter=1, section=1, body="条件概率。")
    result = retrieval.search("条件概率", corpus_dir=tmp_path, embedding_provider="unknown")
    assert result.ok is False
    assert result.reason == PARSE_ERROR


def test_retrieval_default_corpus_dir_is_derived_from_the_module() -> None:
    """默认语料目录**由 `__file__` 推导**（不依赖 cwd —— 计划 §4.7①）。"""
    assert retrieval.DEFAULT_CORPUS_DIR == BACKEND_DIR / "data" / "corpus"


#: `scripts/fetch_corpus.py` —— 唯一被允许的**离线**出网口（域3 的写作用域）。
FETCH_CORPUS_SCRIPT = REPO_ROOT / "scripts" / "fetch_corpus.py"


def load_fetch_corpus_module() -> Any:
    """按路径加载脚本 —— 它不在 `app` 包里，`conftest.py` 的 sys.path 引导不覆盖它。"""
    spec = importlib.util.spec_from_file_location("fetch_corpus_under_test", FETCH_CORPUS_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_fetch_corpus_splits_markdown_into_sections() -> None:
    """切分规则：按二级标题 `## ` 分节；**一份都没有就整份当一节**（计划 §4.7② 的"按 markdown 标题切分"）。"""
    module = load_fetch_corpus_module()

    sections = module.split_sections("# 第 3 章 概率\n\n## 3.1 术语\n\n正文甲。\n\n## 3.2 独立事件\n\n正文乙。\n")
    assert [name for name, _ in sections] == ["3.1 术语", "3.2 独立事件"]
    assert sections[0][1] == "正文甲。"
    assert [name for name, _ in module.split_sections("没有二级标题的一整份正文。")] == ["（未命名小节）"]


def test_fetch_corpus_refuses_a_licence_outside_the_whitelist(tmp_path: Path) -> None:
    """★ 白名单不是注释：许可不在枚举内 ⇒ **拒绝执行、非零退出、一个文件都不写**。"""
    module = load_fetch_corpus_module()

    code = module.main(
        [
            "--url",
            "https://example.invalid/x.md",
            "--title",
            "第 3 章 条件概率",
            "--license",
            "CC-BY-NC-4.0",
            "--cite-prefix",
            "probstats-03",
            "--out-dir",
            str(tmp_path),
        ]
    )

    assert code != 0
    assert list(tmp_path.rglob("*.md")) == []


def test_fetch_corpus_demo_corpus_is_retrievable(tmp_path: Path) -> None:
    """降级语料必须**可再生成**（它不入仓 ⇒ 否则"有语料"这条路径永远没有样本）。"""
    module = load_fetch_corpus_module()

    assert module.main(["--demo", "--out-dir", str(tmp_path)]) == 0

    files = sorted(tmp_path.rglob("*.md"))
    assert [path.relative_to(tmp_path).as_posix() for path in files] == [
        "demo/ch01/sec01.md",
        "demo/ch01/sec02.md",
    ]
    text = files[0].read_text(encoding="utf-8")
    assert "演示语料（自撰，非教材）" in text  # ★ 如实标注，不冒充教材
    assert "license: CC0-1.0" in text
    assert "cite_id: demo-01-01" in text

    result = retrieval.search("条件概率", corpus_dir=tmp_path)

    assert result.ok is True
    assert result.value["hits"][0]["cite_id"].startswith("demo-01-")


def test_tool_failures_enter_the_event_stream(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """★ R-Q ③ 的落点：工具失败**必须**进事件流，不得静默吞掉。

    口径是**契约帧**（`graph/events.FrameSink`）：S3 之后节点发的是帧；`RecordingEventSink`
    那条 ID-only 纪律属**日志**（`core/logging.py`）—— 两者不可互换（`graph/state.py` 的说明）。

    ★ 检索这一格用**指向不存在的语料目录**来保证"一定失败"（默认目录被 monkeypatch），
    否则"本机有/没有 `backend/data/corpus`"会让这条用例的结论随环境漂。
    """
    monkeypatch.setenv("PROBCREW_CORPUS_DIR", str(tmp_path / "missing-corpus"))
    collector = FrameCollector(FrameSink())
    ctx = NodeContext.for_node("solve", events=collector)

    solve.run({"run_id": "run_1", "session_id": "sess_1", "query": "求 2+2"}, ctx)

    failed = [
        frame for frame in collector.frames if frame.type == "tool.result" and not frame.payload["ok"]
    ]
    # retrieval（无可用语料 ⇒ cite_unavailable）与 llm（缺凭据）两条失败都可见
    assert [frame.payload["tool"] for frame in failed] == ["retrieval", "llm"]


def test_egress_libraries_only_appear_in_the_llm_module() -> None:
    offenders: dict[str, list[str]] = {}
    for path in APP_DIR.rglob("*.py"):
        if path == ALLOWED_EGRESS_FILE:
            continue
        bad = sorted(imported_roots(path) & EGRESS_LIBS)
        if bad:
            offenders[str(path.relative_to(BACKEND_DIR))] = bad
    assert offenders == {}


# --------------------------------------------------------------------------- #
# S2 · 两个验证手段（docs/06 §4 第 11 项：A/B 级可达）
# --------------------------------------------------------------------------- #
VERIFICATION_CONTRACT = json.loads(
    (REPO_ROOT / "contracts" / "verification.schema.json").read_text(encoding="utf-8")
)
CHECK_SCHEMA = VERIFICATION_CONTRACT["definitions"]["check"]


def assert_check_is_contract_shaped(check: "dict[str, Any]") -> None:
    """★ 用**真 jsonschema** 校验 ``definitions.check`` —— 与 `docs/04 §7` 校验① 同一口径。

    为什么不让它"看起来像"契约：形状是**装配方的输入**（`graph/nodes/verify.py` 只搬运），
    这里漂一个键名，坏的是 `verification.report` 整条链（F3 的 `must_render` 也跟着空）。
    """
    jsonschema.validate(instance=check, schema=CHECK_SCHEMA)


def test_s2_methods_come_from_the_verification_contract() -> None:
    # 手段名与可达条件是**契约里的枚举**，本仓不自造（`docs/04 §7` 校验⑤ 的同口径）。
    enum = CHECK_SCHEMA["properties"]["method"]["enum"]
    reachability = VERIFICATION_CONTRACT["x-level-reachability"]
    assert sympy_recompute.METHOD in enum
    assert symbolic_equivalence.METHOD in enum
    assert reachability["A"]["requires_any"] == [sympy_recompute.METHOD]
    assert reachability["B"]["requires_any"] == [symbolic_equivalence.METHOD]


def test_s2_tools_expose_entry_points() -> None:
    # `app/tools/__init__.py` 的约定：一个工具一个模块，模块必须暴露 `ENTRY`。
    assert sympy_recompute.ENTRY is sympy_recompute.recompute
    assert symbolic_equivalence.ENTRY is symbolic_equivalence.equivalent


def test_recompute_accepts_an_exact_answer() -> None:
    result = sympy_recompute.recompute("1/6 + 1/12", expected="0.25")
    assert result.ok is True
    assert result.reason is None
    assert result.value["passed"] is True
    assert result.value["method"] == "sympy_recompute"
    assert_check_is_contract_shaped(result.value)


def test_recompute_accepts_a_decimal_answer_within_tolerance() -> None:
    # 模型给 12 位小数、SymPy 给精确值 ⇒ 不可能逐位相等，靠相对容差收口。
    result = sympy_recompute.recompute("1/3", expected="0.333333333333")
    assert result.value["passed"] is True
    assert "容差" in result.value["detail"]


def test_recompute_flags_an_inconsistent_answer() -> None:
    # ★ 独立重算出 1/4，解答写 0.58 ⇒ 结论是"不通过"。注意 **`ok` 仍为真**：
    #   "结论是不通过"不是工具失败 —— 写成失败会让 §4.4③ 的重算流程永远触发不了。
    result = sympy_recompute.recompute("1/6 + 1/12", expected="0.58")
    assert result.ok is True
    assert result.value["passed"] is False
    assert result.value["evidence"] == {"expected": "0.580000000000000", "actual": "1/4"}
    assert_check_is_contract_shaped(result.value)


@pytest.mark.parametrize("bad", ["sin(", "(1", "1,2", "log"])
def test_recompute_treats_unparsable_input_as_not_executed(bad: str) -> None:
    # ★ 未执行 ⇒ `ok` 为假 + `parse_error`；按 `docs/02 §4.4②` **不算通过、也不算不通过**。
    result = sympy_recompute.recompute(bad, expected="0")
    assert (result.ok, result.reason) == (False, PARSE_ERROR)


@pytest.mark.parametrize(
    "hostile",
    [
        "__import__('os').system('echo pwned')",
        "open('x')",
        "a.b",
        "x[0]",
        "globals()",
        "1;2",
    ],
)
def test_verification_tools_reject_untrusted_expressions(hostile: str) -> None:
    # 表达式来自**模型输出**，而 `parse_expr` 底层是 `eval` ⇒ 白名单守卫是第一道防线。
    assert sympy_recompute.recompute(hostile, expected="0").reason == INVALID_REQUEST
    assert symbolic_equivalence.equivalent(hostile, "0").reason == INVALID_REQUEST


def test_guard_rejects_before_the_string_reaches_eval(monkeypatch: pytest.MonkeyPatch) -> None:
    """★ 不只看返回码：**证明那条载荷根本没被送进 `parse_expr`**（它底层就是 `eval`）。

    换成"写一个标记文件、再断言文件不存在"也能说明问题，但那要多一个可写目录；这条用例把
    `parse_expr` 整个换成"被调用即失败"，覆盖的是同一件事，而且不依赖文件系统。
    """

    def explode(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("守卫没拦住 —— 不可信字符串被送进了 parse_expr（底层是 eval）")

    monkeypatch.setattr(expression_guard, "parse_expr", explode)
    for hostile in ("__import__('os').system('echo pwned')", "open('x')", "a.b", "x[0]"):
        with pytest.raises(expression_guard.ExpressionRejected) as excinfo:
            expression_guard.parse(hostile)
        assert excinfo.value.kind == INVALID_REQUEST


def test_expression_namespace_keeps_builtins_out() -> None:
    """第 3 层防线（给"前两层被绕过"留的）：命名空间里**拿不到任何内置函数**。

    直接用 `eval` 是为了对准真实机制 —— `parse_expr` 的最后一跳就是 `eval(code, global_dict, …)`，
    而 `global_dict` 里的 `__builtins__` 一旦缺失，Python 会**自动补上真内置**。
    """
    namespace = dict(expression_guard._GLOBAL_DICT)  # noqa: SLF001 - 校验的就是这个命名空间
    with pytest.raises(NameError):
        eval("__import__('os')", namespace)  # noqa: S307 - 本用例要验证的正是这一跳


def test_over_long_expression_is_invalid_request() -> None:
    # R-A 的同精神：不可信字符串必须有上界（否则一次答疑能被一个超长式子拖住）。
    over_long = "1" * (expression_guard.MAX_EXPRESSION_LENGTH + 1)
    result = sympy_recompute.recompute(over_long, expected="0")
    assert (result.ok, result.reason) == (False, INVALID_REQUEST)


def test_equivalent_accepts_symbolically_equal_forms() -> None:
    result = symbolic_equivalence.equivalent("sin(x)^2 + cos(x)^2", "1")
    assert result.ok is True
    assert result.value["passed"] is True
    assert result.value["method"] == "symbolic_equivalence"
    assert_check_is_contract_shaped(result.value)


def test_equivalent_calls_a_nonzero_constant_difference_unequal() -> None:
    # 差化简成非零常数（-1）⇒ 这一支本身就是结论，不需要反例。
    result = symbolic_equivalence.equivalent("x^2 + 1", "x^2 + 2")
    assert result.value["passed"] is False
    assert "非零常数" in result.value["detail"]
    assert "evidence" not in result.value


def test_equivalent_gives_a_counterexample_when_it_cannot_decide() -> None:
    # 差是 `-x`：化简不动、但也没证明不等价 ⇒ 保守判"未判定"，并给数值反例。
    result = symbolic_equivalence.equivalent("x^2 + 1", "x^2 + x + 1")
    assert result.value["passed"] is False
    assert "未能判定" in result.value["detail"]
    assert result.value["evidence"]["counterexample"].startswith("x=")
    assert_check_is_contract_shaped(result.value)


def test_equivalent_reports_parse_error() -> None:
    result = symbolic_equivalence.equivalent("(1", "0")
    assert (result.ok, result.reason) == (False, PARSE_ERROR)


def test_run_bounded_gives_up_at_the_deadline() -> None:
    # 截止时间的语义是"我不再等它"（到点抛 TIMEOUT ⇒ 未执行，不是不通过）。
    with pytest.raises(expression_guard.ExpressionRejected) as excinfo:
        expression_guard.run_bounded(lambda: time.sleep(0.3), 1)  # noqa: SLF001
    assert excinfo.value.kind == TIMEOUT


def test_timeout_is_reported_as_not_executed(monkeypatch: pytest.MonkeyPatch) -> None:
    def give_up(call: Any, timeout_ms: int) -> Any:
        raise expression_guard.ExpressionRejected(TIMEOUT, "测试注入：到点不再等")

    monkeypatch.setattr(sympy_recompute, "run_bounded", give_up)
    result = sympy_recompute.recompute("1/2", expected="0.5")
    assert (result.ok, result.reason) == (False, TIMEOUT)


def test_sympy_stays_out_of_the_graph_layer() -> None:
    # `docs/03 §3.2` 第 2 条：业务逻辑不得写进图节点 —— 计算库出现在节点里即红灯。
    # ★ 判据只覆盖 `graph/`：`docs/03 §4` 明写"分布计算与性质推导（SymPy）"**属于 `domain`**。
    offenders = [
        str(path.relative_to(BACKEND_DIR))
        for path in (APP_DIR / "graph").rglob("*.py")
        if "sympy" in imported_roots(path)
    ]
    assert offenders == []
