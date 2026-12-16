import test from 'node:test'
import assert from 'node:assert/strict'
import { traceLabel } from '../components/agent-chat.js'
import { recordFrame } from '../features/assistant/events.js'
import { createState } from '../features/assistant/state.js'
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

test('model warning distinguishes per-turn call failure from missing configuration', () => {
  assert.equal(modelWarningMessage('ok', ''), null)
  assert.match(modelWarningMessage('unavailable', 'invalid_request'), /模型本轮调用失败/)
  assert.match(modelWarningMessage('unavailable', 'model_quota_exceeded'), /受限或额度不足/)
  assert.match(modelWarningMessage('unavailable', 'model_key_invalid'), /凭据无效/)
  assert.match(modelWarningMessage('unavailable', 'endpoint_missing'), /可用模型端点/)
  assert.match(modelWarningMessage('stream_unavailable', ''), /不支持流式输出/)
})
