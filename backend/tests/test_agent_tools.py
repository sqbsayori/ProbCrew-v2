"""Agent 工具底座与 B5.1/B5.2 只读工具用例。"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict, Field

from app.core import db
from app.identity import users
from app.learning import visualization
from app.graph.agent_tools import ENABLED_TOOL_NAMES, build_agent_tool_registry
from app.graph.agent_tools import course, learning
from app.tools.agent import (
    AgentToolRegistry,
    ObservationBudget,
    ObservationBudgetExceeded,
    ObservationPack,
    ToolContext,
    ToolPayload,
    ToolSpec,
    compact_json_schema,
)

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "contracts" / "assistant.schema.json").read_text(encoding="utf-8"))


class DemoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


class DemoOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=20)


def _noop_audit(*_: object, **__: object) -> None:
    return None


@pytest.fixture()
def registry() -> AgentToolRegistry:
    return build_agent_tool_registry(audit_sink=_noop_audit)


def test_enabled_tools_are_a_contract_subset(registry: AgentToolRegistry) -> None:
    declared = set(SCHEMA["definitions"]["toolName"]["enum"])
    assert set(ENABLED_TOOL_NAMES) <= declared
    assert len(ENABLED_TOOL_NAMES) == 7
    assert registry.names() == tuple(sorted(ENABLED_TOOL_NAMES))
    policy = SCHEMA["x-tool-policy"]
    assert policy["turn_max_model_context_chars"] == 3000
    assert policy["tools"]["search_course_evidence"]["max_k"] == 5


def test_compact_json_schema_preserves_nested_structures_for_future_tools() -> None:
    class NestedOptions(BaseModel):
        mode: str

    class NestedInput(BaseModel):
        model_config = ConfigDict(extra="forbid")
        options: NestedOptions

    schema = compact_json_schema(NestedInput)
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["options"]
    assert "title" not in schema
    assert "NestedOptions" in schema.get("$defs", {})
    assert schema["properties"]["options"].get("$ref") == "#/$defs/NestedOptions"


def test_registry_rejects_duplicate_and_invalid_names() -> None:
    registry = AgentToolRegistry(audit_sink=_noop_audit)
    registry.register(ToolSpec('valid_tool', DemoInput, lambda _ctx, args: ToolPayload({}, {'text': args.text})))
    with pytest.raises(ValueError):
        registry.register(ToolSpec('valid_tool', DemoInput, lambda _ctx, args: ToolPayload({}, {'text': args.text})))
    with pytest.raises(ValueError):
        registry.register(ToolSpec('bad*', DemoInput, lambda _ctx, args: ToolPayload({}, {'text': args.text})))
    allowlisted = AgentToolRegistry(audit_sink=_noop_audit, allowed_names=('valid_tool',))
    with pytest.raises(ValueError):
        allowlisted.register(ToolSpec('outside', DemoInput, lambda _ctx, args: ToolPayload({}, {'text': args.text})))


def test_execute_rejects_unknown_invalid_and_bad_context() -> None:
    registry = AgentToolRegistry(audit_sink=_noop_audit)
    registry.register(ToolSpec('echo', DemoInput, lambda _ctx, args: ToolPayload({'raw': args.text}, {'text': args.text})))
    registry.register(ToolSpec('needs_db', DemoInput, lambda _ctx, args: ToolPayload({}, {'text': args.text}), requires_connection=True))
    ctx = ToolContext('usr_test')
    assert registry.execute('call_1', 'missing', {}, ctx).error_code == 'tool_not_found'
    assert registry.execute('call_2', 'echo', {'text': 'x', 'extra': 1}, ctx).error_code == 'invalid_argument'
    course_registry = build_agent_tool_registry(audit_sink=_noop_audit)
    too_many = course_registry.execute('call_k_bad', 'search_course_evidence', {'query': '贝叶斯公式', 'k': 6}, ctx)
    assert too_many.status == 'rejected' and too_many.error_code == 'invalid_argument'
    assert registry.execute('call_3', 'echo', {'text': 'x'}, ToolContext('')).error_code == 'invalid_context'
    missing_db = registry.execute('call_4', 'needs_db', {'text': 'x'}, ctx)
    assert missing_db.status == 'rejected' and missing_db.error_code == 'invalid_context'


def test_execute_validates_model_view_against_output_model() -> None:
    registry = AgentToolRegistry(audit_sink=_noop_audit)
    registry.register(ToolSpec(
        'echo', DemoInput,
        lambda _ctx, args: ToolPayload({'raw': args.text}, {'text': args.text}),
        output_model=DemoOutput,
    ))
    ok = registry.execute('call_output_ok', 'echo', {'text': 'visible'}, ToolContext('usr_test'))
    assert ok.status == 'ok' and ok.observation is not None
    assert ok.observation.data == {'text': 'visible'}

    registry.register(ToolSpec(
        'bad_output', DemoInput,
        lambda _ctx, _args: ToolPayload({'raw': 'secret'}, {'unexpected': 'text', 'extra': True}),
        output_model=DemoOutput,
    ))
    failed = registry.execute('call_output_bad', 'bad_output', {'text': 'visible'}, ToolContext('usr_test'))
    assert failed.status == 'failed' and failed.error_code == 'internal_error'
    assert failed.observation is None and failed.raw_result is None

    registry.register(ToolSpec(
        'too_long_output', DemoInput,
        lambda _ctx, _args: ToolPayload({}, {'text': 'x' * 21}),
        output_model=DemoOutput,
    ))
    oversized = registry.execute('call_output_long', 'too_long_output', {'text': 'visible'}, ToolContext('usr_test'))
    assert oversized.status == 'failed' and oversized.error_code == 'internal_error'


def test_execute_separates_raw_and_model_view() -> None:
    def handler(_ctx: ToolContext, args: DemoInput) -> ToolPayload:
        return ToolPayload(
            raw_result={'full': 'raw-only-content'},
            model_view={'text': args.text},
            evidence_refs=('cite_1', 'cite_1'),
        )

    registry = AgentToolRegistry(audit_sink=_noop_audit)
    registry.register(ToolSpec('echo', DemoInput, handler))
    result = registry.execute('call_1', 'echo', {'text': 'visible'}, ToolContext('usr_test'))
    assert result.status == 'ok'
    assert result.raw_result == {'full': 'raw-only-content'}
    assert result.observation is not None
    assert result.observation.data == {'text': 'visible'}
    assert result.observation.evidence_refs == ('cite_1',)
    assert 'raw-only-content' not in json.dumps(result.observation.data, ensure_ascii=False)


def test_timeout_and_internal_error_are_explicit_and_sanitized() -> None:
    def slow(_ctx: ToolContext, _args: DemoInput) -> ToolPayload:
        time.sleep(0.1)
        return ToolPayload({}, {'ok': True})

    def broken(_ctx: ToolContext, _args: DemoInput) -> ToolPayload:
        raise RuntimeError('secret internal detail')

    registry = AgentToolRegistry(audit_sink=_noop_audit)
    registry.register(ToolSpec('slow', DemoInput, slow, timeout_seconds=0.01))
    registry.register(ToolSpec('broken', DemoInput, broken))
    ctx = ToolContext('usr_test')
    timeout = registry.execute('call_slow', 'slow', {'text': 'x'}, ctx)
    failed = registry.execute('call_broken', 'broken', {'text': 'x'}, ctx)
    assert timeout.status == 'failed' and timeout.error_code == 'timeout'
    assert failed.status == 'failed' and failed.error_code == 'internal_error'
    assert 'secret' not in repr(failed)


def test_observation_budget_and_audit_have_no_content() -> None:
    logs: 'list[tuple[str, dict[str, object]]]' = []
    def audit(action: str, **fields: object) -> None:
        logs.append((action, dict(fields)))

    registry = AgentToolRegistry(audit_sink=audit)
    registry.register(ToolSpec('big', DemoInput, lambda _ctx, args: ToolPayload({}, {'text': args.text}), max_model_context_chars=10))
    big = registry.execute('call_big', 'big', {'text': 'x' * 50}, ToolContext('usr_test'))
    assert big.status == 'failed' and big.error_code == 'observation_budget_exceeded'
    action, fields = logs[-1]
    assert action == 'agent.tool'
    assert 'text' not in fields and 'query' not in fields
    assert set(fields) <= {'tool_id', 'call_id', 'status', 'reason', 'turn_id'}

    budget = ObservationBudget(max_total_chars=20)
    budget.add(ObservationPack({'x': 'x' * 10}, (), 10))
    with pytest.raises(ObservationBudgetExceeded):
        budget.add(ObservationPack({'x': 'x' * 11}, (), 11))


def _hit(cite_id: str, title: str = '证据') -> 'dict[str, object]':
    return {
        'cite_id': cite_id,
        'title': title,
        'chapter': 1,
        'section': '§1',
        'page_start': 1,
        'page_end': 2,
        'heading_path': ['第一章'],
        'open_url': '/api/knowledge/documents/doc_demo/versions/ver_000000000001/file',
        'snippet': '贝叶斯公式的短引文',
        'excerpt': '贝叶斯公式的完整证据正文。' * 5,
        'score': 0.9,
    }


def _install_search(monkeypatch: pytest.MonkeyPatch, result: 'dict[str, object]', manifest: 'dict[str, object] | None') -> None:
    monkeypatch.setattr(course.rag_search, 'search', lambda *args, **kwargs: result)
    monkeypatch.setattr(course, '_concept_manifest', lambda: manifest)


def test_search_course_evidence_filters_by_concept_map(monkeypatch: pytest.MonkeyPatch, registry: AgentToolRegistry) -> None:
    _install_search(
        monkeypatch,
        {'status': 'ok', 'hits': [_hit('cite_a'), _hit('cite_b'), _hit('cite_c')]},
        {'concepts': {'kc_bayes_formula': {'cite_ids': ['cite_a', 'cite_c']}}},
    )
    result = registry.execute(
        'call_search',
        'search_course_evidence',
        {'query': '贝叶斯公式', 'k': 3, 'kc_ids': ['kc_bayes_formula']},
        ToolContext('usr_test'),
    )
    assert result.status == 'ok'
    assert result.observation is not None
    assert result.observation.data['filtered'] is True
    assert [hit['cite_id'] for hit in result.observation.data['hits']] == ['cite_a', 'cite_c']
    assert result.observation.evidence_refs == ('cite_a', 'cite_c')


def test_search_course_evidence_degrades_when_concept_map_is_missing(
    monkeypatch: pytest.MonkeyPatch, registry: AgentToolRegistry
) -> None:
    _install_search(
        monkeypatch,
        {'status': 'ok', 'hits': [_hit('cite_a')]},
        None,
    )
    result = registry.execute(
        'call_search',
        'search_course_evidence',
        {'query': '贝叶斯公式', 'k': 1, 'kc_ids': ['kc_bayes_formula']},
        ToolContext('usr_test'),
    )
    assert result.status == 'ok'
    assert result.observation is not None
    assert result.observation.data['filtered'] is False
    assert 'concept_map_unavailable' in result.observation.data['warnings']
    assert result.observation.data['hits'][0]['cite_id'] == 'cite_a'


def test_search_course_evidence_empty_and_unavailable(monkeypatch: pytest.MonkeyPatch, registry: AgentToolRegistry) -> None:
    _install_search(monkeypatch, {'status': 'empty', 'hits': []}, None)
    empty = registry.execute(
        'call_empty', 'search_course_evidence', {'query': '不存在', 'k': 1}, ToolContext('usr_test')
    )
    assert empty.status == 'ok' and empty.observation is not None
    assert empty.observation.data['status'] == 'empty'

    _install_search(monkeypatch, {'status': 'unavailable', 'hits': []}, None)
    unavailable = registry.execute(
        'call_unavailable', 'search_course_evidence', {'query': '贝叶斯公式', 'k': 1}, ToolContext('usr_test')
    )
    assert unavailable.status == 'failed'
    assert unavailable.error_code == 'dependency_unavailable'


def test_search_observation_is_budget_bounded_with_long_hits(
    monkeypatch: pytest.MonkeyPatch, registry: AgentToolRegistry
) -> None:
    long_hit = _hit('cite_long')
    long_hit['title'] = '标题' * 100
    long_hit['heading_path'] = ['路径' * 100] * 8
    long_hit['snippet'] = '证据' * 500
    _install_search(monkeypatch, {'status': 'ok', 'hits': [long_hit] * 5}, None)
    result = registry.execute(
        'call_long_search',
        'search_course_evidence',
        {'query': '贝叶斯公式', 'k': 5},
        ToolContext('usr_test'),
    )
    assert result.status == 'ok' and result.observation is not None
    assert result.observation.char_count <= 1500
    assert result.observation.data['truncated'] is True


def test_course_context_is_deterministic_and_include_is_bounded(registry: AgentToolRegistry) -> None:
    ctx = ToolContext('usr_test')
    result = registry.execute(
        'call_context',
        'get_course_context',
        {
            'kc_id': 'kc_bayes_formula',
            'include': ['node', 'prerequisites', 'formulas', 'evidence_entry'],
            'max_items': 5,
        },
        ctx,
    )
    assert result.status == 'ok'
    assert result.observation is not None
    data = result.observation.data
    direct = {item['kc_id'] for item in data['prerequisites']['direct']}
    transitive = {item['kc_id'] for item in data['prerequisites']['transitive']}
    assert {'kc_conditional_probability', 'kc_total_probability'} <= direct
    assert 'kc_event_operation' in transitive
    assert data['formulas'][0]['fm_id'] == 'fm_bayes'
    assert data['evidence_entry']['query'].count('贝叶斯公式') == 1

    minimal = registry.execute(
        'call_min', 'get_course_context', {'kc_id': 'kc_bayes_formula', 'include': ['node']}, ctx
    )
    assert minimal.status == 'ok' and minimal.observation is not None
    assert 'formulas' not in minimal.observation.data
    assert 'prerequisites' not in minimal.observation.data

    invalid = registry.execute(
        'call_bad', 'get_course_context', {'kc_id': 'kc_bayes_formula', 'include': ['unknown']}, ctx
    )
    assert invalid.status == 'rejected' and invalid.error_code == 'invalid_argument'
    missing = registry.execute(
        'call_missing', 'get_course_context', {'kc_id': 'kc_missing'}, ctx
    )
    assert missing.status == 'failed' and missing.error_code == 'not_found'


def test_course_map_current_and_validation(registry: AgentToolRegistry) -> None:
    ctx = ToolContext('usr_test')
    result = registry.execute(
        'call_map', 'get_course_map', {'scope': 'current', 'current_kc_id': 'kc_bayes_formula'}, ctx
    )
    assert result.status == 'ok' and result.observation is not None
    assert result.observation.data['current_node']['kc_id'] == 'kc_bayes_formula'
    assert result.observation.data['total_chapters'] == 7
    invalid = registry.execute('call_map_bad', 'get_course_map', {'scope': 'current'}, ctx)
    assert invalid.status == 'rejected' and invalid.error_code == 'invalid_argument'


@pytest.fixture()
def learning_context(tmp_path, monkeypatch):
    monkeypatch.setenv('PROBCREW_DB_PATH', str(tmp_path / 'agent-tools.sqlite'))
    conn = db.initialize()
    first = users.create_user(
        conn, username='tool_first', password='pw-123456', display_name='第一位', role='student', created_by='cli'
    )['user_id']
    second = users.create_user(
        conn, username='tool_second', password='pw-123456', display_name='第二位', role='student', created_by='cli'
    )['user_id']
    now = time.time()
    for user_id, topic in ((first, 'kc_bayes_formula'), (second, 'kc_conditional_probability')):
        conn.execute(
            'INSERT INTO student_mastery (user_id, topic, attempts, correct, updated_at) VALUES (?, ?, 1, 0, ?)',
            (user_id, topic, now),
        )
        conn.execute(
            'INSERT INTO student_attempt (attempt_id, user_id, item_id, session_id, kc_ids, correct, score,'
            ' answer_raw, answer_normalized, expected, hint_used, duration_ms, attempt_no, source, grader,'
            ' created_at, asset_version, mistake_matched) VALUES (?, ?, ?, ?, ?, 0, 0.0, ?, ?, ?, 0, 100, 1,'
            ' ?, ?, ?, ?, 0)',
            (
                f'att_{user_id[-6:]}', user_id, 'prob_bayes_01', 'ses_test',
                json.dumps([topic]), '0', '0', '1', 'practice', 'deterministic', now, 'rev_test',
            ),
        )
    conn.commit()
    yield conn, first, second
    conn.close()


def test_learning_snapshot_is_owner_scoped_and_explicit_about_unavailable_data(
    registry: AgentToolRegistry, learning_context
) -> None:
    conn, first, second = learning_context
    ctx = ToolContext(first, connection=conn)
    result = registry.execute(
        'call_snapshot', 'get_learning_snapshot',
        {'include': ['mastery', 'wrong_questions', 'journey', 'recent_summary'], 'limit': 3}, ctx,
    )
    assert result.status == 'ok' and result.observation is not None
    data = result.observation.data
    assert data['total_attempts'] == 1
    assert data['mastery']['topics'][0]['topic'] == 'kc_bayes_formula'
    assert data['journey']['status'] == 'empty'
    assert data['recent_summary']['status'] == 'empty'
    assert data['weak']['available'] is False
    assert 'weak_points' not in data

    other = registry.execute('call_other', 'get_learning_snapshot', {}, ToolContext(second, connection=conn))
    assert other.observation is not None
    assert other.observation.data['mastery']['topics'][0]['topic'] == 'kc_conditional_probability'


def test_catalog_tools_normalize_natural_language_queries(
    registry: AgentToolRegistry, learning_context
) -> None:
    conn, first, _ = learning_context
    ctx = ToolContext(first, connection=conn)
    visualization_result = registry.execute(
        'call_viz_natural',
        'query_visualization_catalog',
        {'scope': 'standard', 'query': '泊松分布有哪些可视化资源', 'limit': 5},
        ctx,
    )
    assert visualization_result.status == 'ok' and visualization_result.observation is not None
    assert {item['asset_id'] for item in visualization_result.observation.data['items']} == {
        'vizstd_poisson', 'vizstd_experiment_poisson'
    }
    case_result = registry.execute(
        'call_case_natural',
        'query_case_catalog',
        {'scope': 'teacher', 'query': '贝叶斯公式有哪些现实案例', 'limit': 5},
        ctx,
    )
    assert case_result.status == 'ok' and case_result.observation is not None
    assert case_result.observation.data['items'][0]['case_id'] == 'case_bayes_screening'


def test_visualization_query_handles_t_distribution_aliases_without_conflicting_kc(
    registry: AgentToolRegistry, learning_context
) -> None:
    conn, first, _ = learning_context
    ctx = ToolContext(first, {'route': '#/assistant'}, conn)
    natural = registry.execute(
        'call_viz_t_natural', 'query_visualization_catalog',
        {'scope': 'auto', 'query': '介绍一下贝叶斯公式，还有t分布的图', 'limit': 3}, ctx,
    )
    assert natural.status == 'ok' and natural.observation is not None
    assert [item['asset_id'] for item in natural.observation.data['items']] == ['vizstd_student_t']
    alias = registry.execute(
        'call_viz_t_alias', 'query_visualization_catalog',
        {'scope': 'standard', 'distribution': 't'}, ctx,
    )
    assert alias.status == 'ok' and alias.observation is not None
    assert alias.observation.data['items'][0]['asset_id'] == 'vizstd_student_t'


def test_case_and_visualization_tools_return_bounded_summaries(
    registry: AgentToolRegistry, learning_context
) -> None:
    conn, first, _ = learning_context
    ctx = ToolContext(first, connection=conn)
    catalog_result = registry.execute(
        'call_cases', 'query_case_catalog', {'scope': 'teacher', 'kc_ids': ['kc_bayes_formula']}, ctx
    )
    assert catalog_result.status == 'ok' and catalog_result.observation is not None
    assert catalog_result.observation.data['items'][0]['case_id'] == 'case_bayes_screening'

    case_result = registry.execute(
        'call_case', 'get_case', {'case_id': 'case_bayes_screening'}, ctx
    )
    assert case_result.status == 'ok' and case_result.observation is not None
    assert case_result.observation.data['title'] == '贝叶斯公式'
    assert 'steps' not in case_result.observation.data
    assert case_result.observation.data['step_titles']

    personal = registry.execute(
        'call_personal_cases', 'query_case_catalog', {'scope': 'personal'}, ctx
    )
    assert personal.status == 'ok' and personal.observation is not None
    assert personal.observation.data['items'] == []
    assert 'personal_cases_not_available' in personal.observation.data['warnings']

    standard = registry.execute(
        'call_viz', 'query_visualization_catalog', {'scope': 'standard', 'kc_id': 'kc_bayes_formula'}, ctx
    )
    assert standard.status == 'ok' and standard.observation is not None
    assert standard.observation.data['items'][0]['asset_id'] == 'vizstd_bayes_disease'
    assert standard.observation.data['personal_status'] == 'not_requested'
    denied_mine = registry.execute('call_mine_denied', 'query_visualization_catalog', {'scope': 'mine'}, ctx)
    assert denied_mine.status == 'ok' and denied_mine.observation is not None
    assert denied_mine.observation.data['status'] == 'personal_assets_disabled'

    spec = {
        'contract_type': 'visualization_spec', 'visualization_id': 'viz_agent_test', 'kind': 'pmf_pdf_cdf',
        'title': 'Agent 目录测试', 'concept_ids': ['kc_binomial_distribution'], 'series': [
            {'series_id': 'series_1', 'label': 'n=10', 'distribution': 'binomial', 'parameters': {'n': 10, 'p': 0.3}},
        ], 'display': {'views': ['pmf'], 'selected_x': 3}, 'evidence_refs': [],
        'explanation_points': ['用于测试。'], 'renderer_version': 'v1',
    }
    asset, _ = visualization.save_asset(conn, first, {'spec': spec, 'title': 'Agent 目录测试'})
    selected_ctx = ToolContext(
        first,
        page_context={'selected_asset_id': asset['asset_id']},
        connection=conn,
    )
    selected = registry.execute(
        'call_selected', 'query_visualization_catalog', {'scope': 'mine'}, selected_ctx
    )
    assert selected.status == 'ok' and selected.observation is not None
    assert any(item['asset_id'] == asset['asset_id'] for item in selected.observation.data['items'])
    visualization.set_preferences(conn, first, True)
    mine = registry.execute(
        'call_mine', 'query_visualization_catalog', {'scope': 'mine', 'query': 'Agent 目录'}, ctx
    )
    assert mine.status == 'ok' and mine.observation is not None
    assert any(item['asset_id'] == asset['asset_id'] for item in mine.observation.data['items'])


def test_visualization_empty_exposes_standard_kc_coverage(registry, learning_context):
    conn, first, _ = learning_context
    ctx = ToolContext(first, {'route': '#/assistant'}, conn)
    result = registry.execute(
        'call_viz_empty_coverage',
        'query_visualization_catalog',
        {'scope': 'auto', 'query': '先看错题再推荐可视化', 'limit': 3},
        ctx,
    )
    assert result.status == 'ok' and result.observation is not None
    data = result.observation.data
    assert data['status'] == 'empty'
    assert data['personal_status'] == 'personal_assets_disabled'
    assert 'kc_bayes_formula' in data['available_standard_kcs']


def test_snapshot_dedupes_wrong_questions_and_counts_attempts(
    registry: AgentToolRegistry, learning_context
) -> None:
    conn, first, _ = learning_context
    now = time.time()
    for index in range(2):
        conn.execute(
            'INSERT INTO student_attempt (attempt_id, user_id, item_id, session_id, kc_ids, correct, score,'
            ' answer_raw, answer_normalized, expected, hint_used, duration_ms, attempt_no, source, grader,'
            ' created_at, asset_version, mistake_matched) VALUES (?, ?, ?, ?, ?, 0, 0.0, ?, ?, ?, 0, 100, ?,'
            ' ?, ?, ?, ?, 0)',
            (
                f'att_repeat_{index}_{first[-6:]}', first, 'prob_bayes_01', 'ses_test',
                json.dumps(['kc_bayes_formula']), '0', '0', '1', index + 2, 'practice', 'deterministic',
                now + index + 1, 'rev_test',
            ),
        )
    conn.commit()
    ctx = ToolContext(first, connection=conn)
    result = registry.execute(
        'call_snapshot_dedupe', 'get_learning_snapshot',
        {'include': ['wrong_questions'], 'limit': 3}, ctx,
    )
    assert result.status == 'ok' and result.observation is not None
    wrong = result.observation.data['wrong_questions']
    assert [item['item_id'] for item in wrong['items']] == ['prob_bayes_01']
    assert wrong['items'][0]['wrong_count'] == 3
    assert wrong['truncated'] is False

    conn.execute(
        'INSERT INTO student_attempt (attempt_id, user_id, item_id, session_id, kc_ids, correct, score,'
        ' answer_raw, answer_normalized, expected, hint_used, duration_ms, attempt_no, source, grader,'
        ' created_at, asset_version, mistake_matched) VALUES (?, ?, ?, ?, ?, 0, 0.0, ?, ?, ?, 0, 100, 1,'
        ' ?, ?, ?, ?, 0)',
        (
            f'att_second_{first[-6:]}', first, 'prob_other_02', 'ses_test',
            json.dumps(['kc_conditional_probability']), '0', '0', '1', 'practice', 'deterministic',
            now + 5, 'rev_test',
        ),
    )
    conn.commit()
    limited = registry.execute(
        'call_snapshot_limited', 'get_learning_snapshot',
        {'include': ['wrong_questions'], 'limit': 1}, ctx,
    )
    assert limited.status == 'ok' and limited.observation is not None
    limited_wrong = limited.observation.data['wrong_questions']
    assert [item['item_id'] for item in limited_wrong['items']] == ['prob_other_02']
    assert limited_wrong['items'][0]['wrong_count'] == 1
    assert limited_wrong['truncated'] is True


def test_catalog_query_resolves_conversational_case_request(
    registry: AgentToolRegistry, learning_context
) -> None:
    from app.learning import cases as learning_cases

    conn, first, _ = learning_context
    ctx = ToolContext(first, connection=conn)
    assert learning._clean_catalog_query('打开贝叶斯案例看看详情') == '贝叶斯'
    assert learning._kc_id('打开贝叶斯案例看看详情', {}, []) == 'kc_bayes_formula'
    result = registry.execute(
        'call_case_conversation', 'query_case_catalog',
        {'scope': 'teacher', 'query': '打开贝叶斯案例看看详情', 'limit': 5}, ctx,
    )
    assert result.status == 'ok' and result.observation is not None
    assert result.observation.data['items'][0]['case_id'] == 'case_bayes_screening'
    assert result.observation.data['items'][0]['title'] == '贝叶斯公式'
    # 多词查询按 token 全部命中，而不是整串子串匹配。
    tokens = learning_cases.case_catalog(query='贝叶斯 检测')
    assert [item['case_id'] for item in tokens['items']] == ['case_bayes_screening']


def test_search_fallback_uses_distilled_query_only_with_heading_match(
    monkeypatch: pytest.MonkeyPatch, registry: AgentToolRegistry
) -> None:
    calls: "list[str]" = []

    def fake_search(query, **kwargs):
        calls.append(query)
        if query == '样本空间':
            return {'status': 'ok', 'hits': [{**_hit('cite_space'), 'heading_path': ['§2 样本空间、随机事件']}]}
        return {'status': 'empty', 'hits': []}

    monkeypatch.setattr(course.rag_search, 'search', fake_search)
    result = registry.execute(
        'call_search_fallback', 'search_course_evidence',
        {'query': '我做题老是漏掉样本空间，帮我看看问题在哪', 'k': 3}, ToolContext('usr_test'),
    )
    assert result.status == 'ok' and result.observation is not None
    assert calls[-1] == '样本空间'
    assert result.observation.data['status'] == 'ok'
    assert result.observation.data['query_fallback'] == '样本空间'
    assert 'query_fallback_applied' in result.observation.data['warnings']
    assert result.observation.evidence_refs == ('cite_space',)


def test_search_fallback_rejects_unrelated_headings(
    monkeypatch: pytest.MonkeyPatch, registry: AgentToolRegistry
) -> None:
    def fake_search(query, **kwargs):
        if query == '先看':
            return {'status': 'ok', 'hits': [{**_hit('cite_random'), 'heading_path': ['§3 遍历性']}]}
        return {'status': 'empty', 'hits': []}

    monkeypatch.setattr(course.rag_search, 'search', fake_search)
    result = registry.execute(
        'call_search_fallback_neg', 'search_course_evidence',
        {'query': '复习时先看学情再找证据', 'k': 3}, ToolContext('usr_test'),
    )
    assert result.status == 'ok' and result.observation is not None
    assert result.observation.data['status'] == 'empty'
    assert result.observation.data['hits'] == []
    assert 'query_fallback_applied' not in result.observation.data.get('warnings', [])

