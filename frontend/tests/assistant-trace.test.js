import test from 'node:test'
import assert from 'node:assert/strict'
import { buildProcessStages, planReasonLabel, reasoningPreviewLines, traceLabel } from '../components/agent-chat.js'
import { recordFrame } from '../features/assistant/events.js'
import { createState, normalizeStoredHistory } from '../features/assistant/state.js'
import { modelWarningMessage } from '../features/assistant/model-status.js'

test('assistant trace merges tool.call and tool.result by call_id', () => {
  const state = createState()
  recordFrame(state, { type: 'tool.call', payload: { call_id: 'call_1', tool: 'retrieval' } })
  assert.equal(state.trace.length, 1)
  assert.equal(state.trace[0].status, 'running')
  assert.equal(state.trace[0].duration_ms, null)
  assert.equal(state.trace[0].result_count, null)

  recordFrame(state, {
    type: 'tool.result',
    payload: { call_id: 'call_1', tool: 'retrieval', ok: true, duration_ms: 30, data: { hits: [{ cite_id: 'a' }, { cite_id: 'b' }] } },
  })
  assert.equal(state.trace.length, 1)
  assert.equal(state.trace[0].status, 'ok')
  assert.equal(state.trace[0].duration_ms, 30)
  assert.equal(state.trace[0].result_count, 2)
  assert.equal(state.trace[0].call_id, 'call_1')
})

test('assistant trace pairs legacy frames that omit call_id', () => {
  const state = createState()
  recordFrame(state, { type: 'tool.call', payload: { tool: 'llm' } })
  recordFrame(state, { type: 'tool.result', payload: { tool: 'llm', ok: true, duration_ms: 1384, data: { text: 'ok' } } })
  assert.equal(state.trace.length, 1)
  assert.equal(state.trace[0].status, 'ok')
  assert.equal(state.trace[0].duration_ms, 1384)
  assert.equal(state.trace[0].result_count, null)
})

test('trace labels hide absent counts and durations and name legacy tools', () => {
  assert.equal(
    traceLabel({ tool: 'llm', status: 'ok', duration_ms: 1384, result_count: null, reason: '' }),
    '调用模型（llm） · 1384ms',
  )
  assert.equal(
    traceLabel({ tool: 'retrieval', status: 'failed', duration_ms: 30, result_count: null, reason: 'cite_unavailable' }),
    '检索课程证据（retrieval） · 30ms · cite_unavailable',
  )
  assert.equal(
    traceLabel({ tool: 'llm', status: 'running', duration_ms: null, result_count: null, reason: '' }),
    '调用模型（llm）',
  )
})

test('reasoning preview keeps two rolling lines and caps line width', () => {
  assert.deepEqual(
    reasoningPreviewLines('先判断用户目标。再检查课程证据。最后整理回答。'),
    ['再检查课程证据。', '最后整理回答。'],
  )
  const long = '甲'.repeat(110)
  const lines = reasoningPreviewLines(long)
  assert.equal(lines.length, 2)
  assert.ok(lines.every((line) => line.length <= 48))
  assert.deepEqual(reasoningPreviewLines('   '), [])
})

test('reasoning frames stay separate from the answer stream', () => {
  const state = createState()
  recordFrame(state, { type: 'node.start', payload: { node: 'reasoning' } })
  assert.equal(state.reasoning.status, 'thinking')
  assert.equal(state.reasoning.open, true)
  recordFrame(state, { type: 'node.delta', payload: { node: 'reasoning', text: '先分析条件。' } })
  assert.equal(state.reasoning.text, '先分析条件。')
  assert.equal(state.answer.body, '')
  recordFrame(state, { type: 'node.end', payload: { node: 'reasoning', ok: true } })
  assert.equal(state.reasoning.status, 'done')
  assert.equal(state.reasoning.open, false)
  recordFrame(state, { type: 'node.delta', payload: { node: 'compose', text: '最终回答。' } })
  assert.equal(state.answer.body, '最终回答。')
  assert.equal(state.reasoning.text, '先分析条件。')
})

test('model warning distinguishes per-turn call failure from missing configuration', () => {
  assert.equal(modelWarningMessage('ok', ''), null)
  assert.match(modelWarningMessage('unavailable', 'invalid_request'), /模型本轮调用失败/)
  assert.match(modelWarningMessage('unavailable', 'model_quota_exceeded'), /受限或额度不足/)
  assert.match(modelWarningMessage('unavailable', 'model_key_invalid'), /凭据无效/)
  assert.match(modelWarningMessage('unavailable', 'endpoint_missing'), /可用模型端点/)
  assert.match(modelWarningMessage('stream_unavailable', ''), /不支持流式输出/)
})

test('assistant process associates tools with first plan and replan rounds', () => {
  const state = createState()
  recordFrame(state, {
    type: 'plan',
    payload: {
      intent: 'course_question',
      steps: [{ node: 'search_course_evidence', label: '检索课程证据' }],
      summary: '检索课程证据',
      reason: 'deterministic_rule',
      replanned: false,
    },
  })
  recordFrame(state, { type: 'tool.call', payload: { call_id: 'call_1', tool: 'search_course_evidence' } })
  recordFrame(state, { type: 'tool.result', payload: { call_id: 'call_1', tool: 'search_course_evidence', ok: true, duration_ms: 20, data: { hits: [] } } })
  recordFrame(state, {
    type: 'plan',
    payload: {
      intent: 'visualization',
      steps: [{ node: 'query_visualization_catalog', label: '查询可视化资源' }],
      summary: '推荐可视化',
      reason: 'deterministic_retry',
      replanned: true,
    },
  })
  recordFrame(state, { type: 'tool.call', payload: { call_id: 'call_2', tool: 'query_visualization_catalog' } })

  assert.equal(state.plans.length, 2)
  assert.equal(state.plans[0].round, 1)
  assert.equal(state.plans[0].replanned, false)
  assert.equal(state.plans[1].round, 2)
  assert.equal(state.plans[1].replanned, true)
  assert.equal(state.trace[0].round, 1)
  assert.equal(state.trace[1].round, 2)
})

test('process stages expose planning, tools, replan reason and adjustment', () => {
  const stages = buildProcessStages({
    plans: [
      {
        round: 1,
        summary: '理解问题并检索课程证据',
        steps: [{ node: 'search_course_evidence', label: '检索课程证据' }],
      },
      {
        round: 2,
        summary: '推荐相关可视化',
        reason: 'deterministic_retry',
        steps: [{ node: 'query_visualization_catalog', label: '查询可视化资源' }],
      },
    ],
    trace: [
      { tool: 'search_course_evidence', round: 1, status: 'ok' },
      { tool: 'query_visualization_catalog', round: 2, status: 'ok' },
    ],
    reasoning: { status: 'done', text: '整理回答。' },
    running: false,
  })

  assert.deepEqual(stages.map((stage) => stage.label), ['规划', '工具调用', '重规划', '后续工具', '最终回答'])
  assert.equal(stages[0].detail, '理解问题并检索课程证据')
  assert.equal(stages[2].detail, '原因：上一轮结果不足，补充下一步查询')
  assert.match(stages[2].adjustment, /查询可视化资源/)
  assert.equal(stages[4].meta, '已完成')
  assert.equal(planReasonLabel('observation_insufficient'), '上一轮工具结果不足')
})

test('stored history keeps multi-round plans and trace rounds', () => {
  const history = normalizeStoredHistory([{
    query: '看看错题再推荐可视化',
    answer: '回答',
    plans: [
      { round: 1, summary: '读取学情', steps: [{ node: 'get_learning_snapshot', label: '读取学情快照' }] },
      { round: 2, summary: '推荐可视化', replanned: true, reason: 'deterministic_retry', steps: [{ node: 'query_visualization_catalog', label: '查询可视化资源' }] },
    ],
    trace: [
      { tool: 'get_learning_snapshot', round: 1, status: 'ok' },
      { tool: 'query_visualization_catalog', round: 2, status: 'ok' },
    ],
  }])
  assert.equal(history[0].plans.length, 2)
  assert.equal(history[0].plans[1].replanned, true)
  assert.equal(history[0].trace[1].round, 2)
  assert.equal(history[0].plan.round, 2)
})
