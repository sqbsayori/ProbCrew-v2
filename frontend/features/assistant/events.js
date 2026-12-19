/** SSE 帧到学习助手状态的唯一投影层。 */
import { appendCompactTrace, REASONING_TEXT_LIMIT } from './state.js'

function resultCount(data) {
  if (!data || typeof data !== 'object') return null
  if (Array.isArray(data.hits)) return data.hits.length
  if (Array.isArray(data.items)) return data.items.length
  if (Array.isArray(data.step_titles)) return data.step_titles.length
  if (Array.isArray(data.formulas)) return data.formulas.length
  return null
}

function traceItem(state, callId, tool) {
  const items = state.trace || []
  if (callId) {
    const matched = items.find((item) => item.call_id && item.call_id === callId)
    if (matched) return matched
  }
  if (!tool) return null
  return [...items].reverse().find((item) => item.tool === tool && item.status === 'running') || null
}

export function recordFrame(state, frame) {
  if (!frame) return state
  const answer = state.answer
  const payload = frame.payload || {}
  if (frame.type === 'artifact') {
    const artifact = payload.payload || {}
    if (payload.kind === 'assistant_artifact') {
      state.artifacts = [...state.artifacts, artifact]
      if (artifact.artifact_kind === 'evidence' && Array.isArray(artifact.payload?.items)) {
        state.hits = artifact.payload.items.map((item) => ({
          ...item,
          excerpt: item.excerpt || item.quote || '',
          snippet: item.snippet || item.quote || '',
        }))
      }
    }
    if (payload.kind === 'explanation') {
      const raw = String(artifact.body || '')
      try {
        const parsed = JSON.parse(raw)
        answer.body = String(parsed.answer || '')
        answer.steps = Array.isArray(parsed.steps) ? parsed.steps : []
      } catch {
        answer.body = raw
      }
    }
    if (payload.kind === 'solution') {
      answer.steps = Array.isArray(artifact.steps) ? artifact.steps : []
      answer.body = String(artifact.title || '')
    }
    return state
  }

  if (frame.type === 'plan') {
    const plans = Array.isArray(state.plans) ? state.plans : []
    const round = plans.length + 1
    const plan = {
      round,
      intent: String(payload.intent || ''),
      secondaryIntents: Array.isArray(payload.secondary_intents)
        ? payload.secondary_intents.map((item) => String(item)).slice(0, 2)
        : [],
      steps: Array.isArray(payload.steps) ? payload.steps : [],
      summary: String(payload.summary || '').slice(0, 160),
      plannerMode: ['strict', 'guided', 'adaptive'].includes(payload.planner_mode) ? payload.planner_mode : '',
      replanned: Boolean(payload.replanned) || round > 1,
      reason: String(payload.reason || '').slice(0, 80),
    }
    state.plan = plan
    state.plans = [...plans, plan].slice(-4)
    state.currentPlanRound = round
    return state
  }

  if (frame.type === 'tool.call') {
    appendCompactTrace(state, {
      call_id: payload.call_id,
      round: state.currentPlanRound || 1,
      tool: payload.tool,
      status: 'running',
      duration_ms: null,
      result_count: null,
      reason: '',
    })
    return state
  }

  if (frame.type === 'tool.result') {
    const callId = String(payload.call_id || '')
    const item = traceItem(state, callId, payload.tool)
    if (item) {
      item.status = payload.ok ? 'ok' : 'failed'
      item.duration_ms = Number.isFinite(Number(payload.duration_ms)) ? Number(payload.duration_ms) : null
      item.result_count = resultCount(payload.data)
      item.reason = String(payload.reason || '').slice(0, 64)
    } else {
      appendCompactTrace(state, {
        call_id: callId,
        round: state.currentPlanRound || 1,
        tool: payload.tool,
        status: payload.ok ? 'ok' : 'failed',
        duration_ms: Number(payload.duration_ms),
        result_count: resultCount(payload.data),
        reason: payload.reason,
      })
    }
    return state
  }

  if (frame.type === 'node.start' && payload.node === 'reasoning') {
    state.reasoning = { status: 'thinking', text: '', truncated: false, open: true }
    return state
  }

  if (frame.type === 'node.end' && payload.node === 'reasoning') {
    state.reasoning = {
      ...(state.reasoning || {}),
      status: payload.ok === false ? 'failed' : 'done',
      open: false,
    }
    return state
  }

  if (frame.type === 'node.delta') {
    if (payload.node === 'reasoning') {
      const combined = `${state.reasoning?.text || ''}${String(payload.text || '')}`
      state.reasoning = {
        status: state.reasoning?.status === 'idle' ? 'thinking' : (state.reasoning?.status || 'thinking'),
        text: combined.length > REASONING_TEXT_LIMIT ? combined.slice(-REASONING_TEXT_LIMIT) : combined,
        truncated: Boolean(state.reasoning?.truncated) || combined.length > REASONING_TEXT_LIMIT,
        open: state.reasoning?.open !== false,
      }
      return state
    }
    answer.streaming = true
    answer.body = `${answer.body || ''}${String(payload.text || '')}`
    return state
  }

  if (frame.type === 'verification.report') {
    state.verification = payload.report || null
    state.verificationOk = Boolean(payload.ok ?? payload.report?.passed)
    return state
  }

  if (frame.type === 'done') {
    answer.status = String(payload.status || 'done')
    answer.streaming = false
    if (typeof payload.final_answer === 'string') answer.finalAnswer = payload.final_answer
    if (answer.finalAnswer && !answer.body) answer.body = answer.finalAnswer
    state.modelStatus = String(payload.model_status || 'ok')
    state.modelError = String(payload.model_error || '')
    state.contextUsage = payload.context_usage && typeof payload.context_usage === 'object' ? payload.context_usage : state.contextUsage
    return state
  }

  if (frame.type === 'error') {
    answer.status = 'error'
    answer.streaming = false
    answer.error = String(payload.message || payload.code || '模型回答失败')
    if (payload.code === 'model_unreachable' || payload.code === 'model_key_missing') state.modelStatus = 'unavailable'
    return state
  }
  return state
}