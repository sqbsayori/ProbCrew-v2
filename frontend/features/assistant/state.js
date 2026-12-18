/** 学习助手会话状态与本地历史；只保存紧凑摘要，不保存内部提示词。 */

export const EVIDENCE_LIMIT = 3
export const HISTORY_LIMIT = 24
export const REASONING_TEXT_LIMIT = 32000
export const ASSISTANT_HISTORY_PREFIX = 'probc v2.assistant.history.v1'
export const ASSISTANT_SESSION_PREFIX = 'probc v2.assistant.session.v1'

export function assistantHistoryKey(userId) {
  return `${ASSISTANT_HISTORY_PREFIX}:${userId || 'anonymous'}`
}

export function assistantSessionKey(userId) {
  return `${ASSISTANT_SESSION_PREFIX}:${userId || 'anonymous'}`
}

export function newAssistantSessionId() {
  const random = globalThis.crypto?.randomUUID
    ? globalThis.crypto.randomUUID().replaceAll('-', '')
    : `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`
  return `ses_${random}`.slice(0, 128)
}

export function loadAssistantSessionId(userId) {
  try {
    const stored = localStorage.getItem(assistantSessionKey(userId))
    return stored && /^[A-Za-z0-9][A-Za-z0-9_.:-]*$/.test(stored) ? stored : newAssistantSessionId()
  } catch {
    return newAssistantSessionId()
  }
}

export function saveAssistantSessionId(userId, sessionId) {
  try { localStorage.setItem(assistantSessionKey(userId), sessionId) } catch { /* 本页仍可使用内存会话。 */ }
}

export function createState() {
  return {
    phase: 'idle',
    query: '',
    hits: [],
    searchStatus: '',
    answer: {
      status: 'idle',
      body: '',
      finalAnswer: '',
      steps: [],
      citations: [],
      error: '',
      streaming: false,
    },
    citationError: '',
    artifacts: [],
    trace: [],
    plan: null,
    plans: [],
    currentPlanRound: 0,
    verificationOk: null,
    verification: null,
    modelStatus: 'ok',
    modelError: '',
    contextUsage: null,
    reasoning: {
      status: 'idle',
      text: '',
      truncated: false,
      open: true,
    },
    processOpen: true,
    processTouched: false,
  }
}

function positiveRound(value, fallback = 1) {
  const number = Number(value)
  return Number.isInteger(number) && number > 0 ? Math.min(number, 10) : fallback
}

function normalizePlan(value, fallbackRound = 1) {
  if (!value || typeof value !== 'object') return null
  const secondary = Array.isArray(value.secondaryIntents) ? value.secondaryIntents : value.secondary_intents
  const plannerMode = value.plannerMode || value.planner_mode
  return {
    round: positiveRound(value.round, fallbackRound),
    intent: String(value.intent || '').slice(0, 64),
    secondaryIntents: Array.isArray(secondary)
      ? secondary.map((item) => String(item)).slice(0, 2)
      : [],
    summary: String(value.summary || '').slice(0, 160),
    plannerMode: ['strict', 'guided', 'adaptive'].includes(plannerMode) ? plannerMode : '',
    replanned: Boolean(value.replanned),
    reason: String(value.reason || '').slice(0, 80),
    steps: Array.isArray(value.steps) ? value.steps.slice(0, 5).map((item) => ({
      node: String(item?.node || '').slice(0, 64),
      label: String(item?.label || '').slice(0, 64),
    })) : [],
  }
}

function normalizePlans(value, legacyPlan) {
  const source = Array.isArray(value) ? value : []
  const plans = source.map((item, index) => normalizePlan(item, index + 1)).filter(Boolean).slice(0, 4)
  if (!plans.length && legacyPlan) {
    const plan = normalizePlan(legacyPlan, 1)
    if (plan) plans.push(plan)
  }
  return plans
}

function nullableNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

function normalizeTrace(value) {
  if (!Array.isArray(value)) return []
  return value.filter((item) => item && typeof item.tool === 'string').map((item) => ({
    call_id: String(item.call_id || '').slice(0, 128),
    round: positiveRound(item.round, 1),
    tool: String(item.tool).slice(0, 64),
    status: ['running', 'ok', 'failed', 'rejected'].includes(item.status) ? item.status : 'failed',
    duration_ms: nullableNumber(item.duration_ms),
    result_count: nullableNumber(item.result_count),
    reason: String(item.reason || '').slice(0, 64),
  }))
}

function normalizeReasoning(value) {
  const status = ['idle', 'thinking', 'done', 'failed'].includes(value?.status) ? value.status : 'idle'
  return {
    status,
    text: String(value?.text || '').slice(0, REASONING_TEXT_LIMIT),
    truncated: Boolean(value?.truncated),
    open: false,
  }
}

export function normalizeStoredHistory(value) {
  if (!Array.isArray(value)) return []
  return value.filter((turn) => turn && typeof turn.query === 'string').slice(-HISTORY_LIMIT).map((turn) => {
    const plans = normalizePlans(turn.plans, turn.plan)
    return {
      query: String(turn.query).slice(0, 2000),
      answer: String(turn.answer || '').slice(0, 12000),
      citations: Array.isArray(turn.citations) ? turn.citations : [],
      hits: Array.isArray(turn.hits) ? turn.hits.slice(0, EVIDENCE_LIMIT) : [],
      artifacts: Array.isArray(turn.artifacts) ? turn.artifacts.slice(0, 8) : [],
      trace: normalizeTrace(turn.trace),
      plan: plans.length ? plans[plans.length - 1] : normalizePlan(turn.plan),
      plans,
      contextUsage: turn.contextUsage && typeof turn.contextUsage === 'object' ? turn.contextUsage : null,
      modelStatus: ['ok', 'unavailable', 'stream_unavailable', 'stream_interrupted'].includes(turn.modelStatus)
        ? turn.modelStatus
        : 'ok',
      modelError: String(turn.modelError || '').slice(0, 64),
      reasoning: normalizeReasoning(turn.reasoning),
      status: String(turn.status || 'evidence_only').slice(0, 64),
    }
  })
}

export function loadAssistantHistory(userId) {
  try {
    return normalizeStoredHistory(JSON.parse(localStorage.getItem(assistantHistoryKey(userId)) || '[]'))
  } catch {
    return []
  }
}

export function saveAssistantHistory(userId, history) {
  try {
    localStorage.setItem(assistantHistoryKey(userId), JSON.stringify(normalizeStoredHistory(history)))
  } catch {
    /* localStorage 不可用时只保留当前内存会话。 */
  }
}

export function clearAssistantHistory(userId) {
  try {
    localStorage.removeItem(assistantHistoryKey(userId))
  } catch {
    /* 同上。 */
  }
}

export function mergeEvidence(primary, secondary) {
  const merged = []
  const seen = new Set()
  for (const hit of [...primary, ...secondary]) {
    const citeId = String(hit?.cite_id || '')
    if (!citeId || seen.has(citeId)) continue
    seen.add(citeId)
    merged.push(hit)
    if (merged.length >= EVIDENCE_LIMIT) break
  }
  return merged
}

export function evidenceArtifactFromHits(hits) {
  const items = hits.slice(0, EVIDENCE_LIMIT).map((hit) => ({
    cite_id: String(hit.cite_id || ''),
    title: String(hit.title || '课程资料'),
    source_kind: hit.source_kind || 'document',
    quote: String(hit.snippet || hit.excerpt || ''),
    page_start: hit.page_start ?? null,
    page_end: hit.page_end ?? null,
    pdf_page_start: hit.pdf_page_start ?? null,
    pdf_page_end: hit.pdf_page_end ?? null,
    heading_path: Array.isArray(hit.heading_path) ? hit.heading_path : [],
    ...(hit.open_url ? { open_url: hit.open_url } : {}),
  })).filter((item) => item.cite_id && item.quote)
  if (!items.length) return null
  return {
    contract_type: 'assistant_artifact',
    artifact_id: `evidence-${items[0].cite_id}`.slice(0, 128),
    artifact_kind: 'evidence',
    payload: { title: 'RAG · 课程证据', items },
  }
}

export function appendCompactTrace(state, item) {
  state.trace = [...(state.trace || []), normalizeTrace([item])[0]].slice(-20)
}