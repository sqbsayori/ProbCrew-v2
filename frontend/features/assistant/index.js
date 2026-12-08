/** D3-A 综合学习助手：先检索课程证据，再基于本轮 Evidence Pack 生成回答。 */
import { el, mount, qs } from '../../core/dom.js'
import { register } from '../../core/router.js'
import { get, stream } from '../../core/api.js'
import { endpoint, modelKey, user } from '../../core/auth.js'
import {
  assistantArtifactList,
  emptyState,
  evidenceCard,
  notice,
  renderMixedMath,
  skeleton,
} from '../../components/index.js'
import { qaAvailability } from '../../core/model.js'
import {
  patchUiPreferences,
  readUiPreferences,
  UI_PREFERENCE_DEFAULTS,
} from '../../core/ui-preferences.js'

if (!document.querySelector('link[data-assistant-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet',
    href: '/features/assistant/styles.css',
    dataset: { assistantStyle: 'true' },
  }))
}

const EVIDENCE_LIMIT = 3
const CONTEXT_MAX = 4000
const HISTORY_LIMIT = 6
const PANEL_WIDTH_MIN = 320
const PANEL_WIDTH_MAX = 520
const CITATION_REJECTED = '回答未通过课程引用校验，不能作为有依据的课程回答展示。'
const FOLLOW_UP_PATTERN = /^(?:那|这个|这|它|上述|上面|前面|继续|再|还有|两者|二者|它们|其|区别|为什么|怎么|如何|能否|请再|换个说法)/
const ASSISTANT_HISTORY_PREFIX = 'probc v2.assistant.history.v1'
const ASSISTANT_SESSION_PREFIX = 'probc v2.assistant.session.v1'

function assistantHistoryKey() {
  return `${ASSISTANT_HISTORY_PREFIX}:${user()?.user_id || 'anonymous'}`
}

function assistantSessionKey() {
  return `${ASSISTANT_SESSION_PREFIX}:${user()?.user_id || 'anonymous'}`
}

function newAssistantSessionId() {
  const random = globalThis.crypto?.randomUUID
    ? globalThis.crypto.randomUUID().replaceAll('-', '')
    : `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`
  return `ses_${random}`.slice(0, 128)
}

function loadAssistantSessionId() {
  try {
    const stored = localStorage.getItem(assistantSessionKey())
    return stored && /^[A-Za-z0-9][A-Za-z0-9_.:-]*$/.test(stored) ? stored : newAssistantSessionId()
  } catch {
    return newAssistantSessionId()
  }
}

function saveAssistantSessionId(sessionId) {
  try { localStorage.setItem(assistantSessionKey(), sessionId) } catch { /* 本页仍可使用内存会话。 */ }
}

async function fetchAssistantMode() {
  try {
    const body = await get('/api/assistant/config', { silent: true })
    return body?.mode === 'agent' ? 'agent' : 'legacy'
  } catch {
    return 'legacy'
  }
}

function normalizeStoredHistory(value) {
  if (!Array.isArray(value)) return []
  return value.filter((turn) => turn && typeof turn.query === 'string').slice(-HISTORY_LIMIT).map((turn) => ({
    query: String(turn.query).slice(0, 2000),
    answer: String(turn.answer || '').slice(0, 12000),
    citations: Array.isArray(turn.citations) ? turn.citations : [],
    hits: Array.isArray(turn.hits) ? turn.hits.slice(0, EVIDENCE_LIMIT) : [],
    artifacts: Array.isArray(turn.artifacts) ? turn.artifacts.slice(0, 8) : [],
    status: String(turn.status || 'evidence_only').slice(0, 64),
  }))
}

function loadAssistantHistory() {
  try {
    return normalizeStoredHistory(JSON.parse(localStorage.getItem(assistantHistoryKey()) || '[]'))
  } catch {
    return []
  }
}

function saveAssistantHistory(history) {
  try {
    localStorage.setItem(assistantHistoryKey(), JSON.stringify(normalizeStoredHistory(history)))
  } catch {
    /* localStorage 不可用时只保留当前内存会话。 */
  }
}

function clearAssistantHistory() {
  try {
    localStorage.removeItem(assistantHistoryKey())
  } catch {
    /* 同上。 */
  }
}

function createState() {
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
    },
    citationError: '',
    artifacts: [],
    verificationOk: null,
  }
}

function recordFrame(state, frame) {
  if (!frame) return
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
    if (payload.kind === 'cite') {
      answer.citations = Array.isArray(artifact.items) ? artifact.items : []
    }
  } else if (frame.type === 'done') {
    answer.status = String(payload.status || 'done')
    answer.finalAnswer = String(payload.final_answer || '')
  } else if (frame.type === 'error') {
    answer.status = 'error'
    answer.error = String(payload.message || payload.code || '模型回答失败')
  }
}

function normalize(value) {
  return String(value || '').replace(/\s+/g, ' ').trim()
}

function validateCitations(citations, hits) {
  const evidence = new Map(hits.map((hit) => [String(hit.cite_id || ''), normalize(hit.excerpt || hit.snippet || hit.quote)]))
  if (!Array.isArray(citations) || citations.length === 0) {
    return { ok: false, reason: '回答没有给出本轮课程引用。' }
  }
  for (const item of citations) {
    const citeId = String(item?.cite_id || '')
    const quote = normalize(item?.quote).slice(0, 300)
    if (!evidence.has(citeId)) return { ok: false, reason: `引用 ${citeId || '（空）'} 不在本轮证据中。` }
    if (!quote || !evidence.get(citeId).includes(quote)) {
      return { ok: false, reason: `引用 ${citeId} 的原文摘录未在本轮证据中找到。` }
    }
  }
  return { ok: true, reason: '' }
}

function evidenceContext(hits) {
  return hits.map((hit, index) => [
    `[${hit.cite_id || `证据${index + 1}`}] ${hit.title || '课程资料'}`,
    hit.heading_path?.length ? hit.heading_path.join(' / ') : hit.section,
    hit.excerpt || hit.snippet || '',
  ].filter(Boolean).join('\n')).join('\n\n').slice(0, CONTEXT_MAX)
}

function isFollowUp(query) {
  const text = String(query || '').trim()
  return text.length <= 40 && FOLLOW_UP_PATTERN.test(text)
}

function mergeEvidence(primary, secondary) {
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

function evidenceArtifactFromHits(hits) {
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

function historyView(history, { onOpenEvidence } = {}) {
  if (!history.length) return null
  return el('div', { class: 'assistant-thread__history' }, history.flatMap((turn) => [
    el('article', { class: 'assistant-message assistant-message--user' }, [
      el('div', { class: 'assistant-message__body' }, [el('p', { text: turn.query })]),
    ]),
    el('article', { class: 'assistant-message assistant-message--assistant' }, [
      el('div', { class: 'assistant-message__meta', text: '学习助手' }),
      el('div', { class: 'assistant-message__body' }, [
        turn.answer ? renderMixedMath(turn.answer) : el('p', { text: historyFallback(turn.status) }),
        assistantArtifactList(turn.artifacts, {
          onOpenEvidence: () => onOpenEvidence?.(turn.hits),
        }),
        el('p', {
          class: 'assistant__note',
          text: historyStatus(turn),
        }),
      ].filter(Boolean)),
    ]),
  ]))
}

function historyFallback(status) {
  if (status === 'evidence_only') return '本轮仅保留了课程证据。'
  if (status === 'empty') return '本轮没有找到可核对的课程证据。'
  if (status === 'unavailable') return '本轮课程语料暂不可用。'
  if (status === 'error') return '本轮请求失败，问题已保留。'
  if (status === 'citation_rejected') return '本轮回答未通过课程引用校验。'
  return '本轮课程问答记录。'
}

function historyStatus(turn) {
  if (turn.status === 'ok') return `已校验 ${turn.citations.length} 条引用`
  if (turn.status === 'partial') return '本轮部分完成'
  if (turn.status === 'evidence_only') return '仅保留了本轮证据'
  if (turn.status === 'empty') return '本轮未找到可核对的课程证据'
  if (turn.status === 'unavailable') return '本轮课程语料暂不可用'
  if (turn.status === 'citation_rejected') return '本轮回答未通过引用校验'
  if (turn.status === 'error') return '本轮请求失败'
  return '本轮记录已保存'
}

function answerBody(state) {
  const body = state.answer.body || state.answer.finalAnswer
  if (!body) return null
  return el('div', { class: 'assistant__answer-body' }, [renderMixedMath(body)])
}

function answerSteps(state) {
  if (!state.answer.steps.length) return null
  return el('ol', { class: 'assistant__steps' }, state.answer.steps.map((step, index) => el('li', {}, [
    el('strong', { text: `步骤 ${index + 1}` }),
    step.explanation ? el('p', { text: step.explanation }) : null,
    step.formula ? el('div', { class: 'assistant__formula' }, [renderMixedMath(step.formula)]) : null,
  ].filter(Boolean))))
}

function citationsBlock(state) {
  if (!state.answer.citations.length) return null
  const evidence = new Map(state.hits.map((hit) => [String(hit.cite_id || ''), hit]))
  return el('div', { class: 'assistant__citations' }, [
    el('h3', { text: '本轮引用校验' }),
    el('ul', {}, state.answer.citations.map((item) => {
      const hit = evidence.get(String(item.cite_id || ''))
      const pages = hit?.page_start
        ? `教材第 ${hit.page_start}${hit.page_end && hit.page_end !== hit.page_start ? `–${hit.page_end}` : ''} 页`
        : ''
      const heading = Array.isArray(hit?.heading_path) && hit.heading_path.length
        ? hit.heading_path.join(' / ')
        : hit?.section || ''
      return el('li', { dataset: { citeId: String(item.cite_id || '') } }, [
        el('strong', { text: [hit?.title || '课程证据', pages, heading].filter(Boolean).join(' · ') }),
        el('blockquote', { text: item.quote || '引用摘录缺失' }),
      ])
    })),
  ])
}

function renderAnswer(state) {
  if (state.phase === 'searching') return skeleton({ lines: 3 })
  if (state.phase === 'empty') {
    return emptyState({
      title: '没有找到可核对的课程证据',
      hint: '本轮不调用模型；可换一个更具体的定义、公式、定理或章节问题。',
    })
  }
  if (state.phase === 'unavailable') {
    return notice({ message: '课程语料暂不可用，暂时无法检索证据或生成课程回答。', tone: 'warn' })
  }
  if (state.phase === 'evidence_only' || state.phase === 'partial') {
    const body = answerBody(state)
    return el('div', {}, [
      notice({
        message: state.phase === 'evidence_only'
          ? '回答已降级为仅证据模式；当前只展示可核对内容。'
          : '本轮只完成了部分能力，请结合缺失项继续追问。',
        tone: 'info',
      }),
      body,
    ].filter(Boolean))
  }
  if (state.phase === 'citation_rejected') {
    return notice({ message: `${CITATION_REJECTED}${state.citationError ? ` ${state.citationError}` : ''}`, tone: 'danger' })
  }
  if (state.phase === 'error') {
    return notice({ message: state.answer.error || '学习助手回答失败，请稍后重试。', tone: 'danger' })
  }
  if (state.phase === 'generating' && !state.answer.body && !state.answer.finalAnswer) {
    return el('div', {}, [
      el('p', { class: 'assistant__note', text: '正在基于本轮证据生成回答…' }),
      skeleton({ lines: 3 }),
    ])
  }
  if (state.phase !== 'ok' && state.phase !== 'generating' && state.phase !== 'partial' && state.phase !== 'evidence_only') {
    return null
  }
  return el('div', { class: 'assistant__answer' }, [
    answerBody(state),
    answerSteps(state),
    citationsBlock(state),
  ].filter(Boolean))
}

function renderEvidencePanel(hits) {
  if (!hits.length) return emptyState({ title: '本轮暂无证据', hint: '完成一次课程检索后会在这里展示。' })
  return el('div', { class: 'assistant__evidence-list' }, hits.map((hit) => evidenceCard(hit, {
    collapsed: false,
    compact: true,
  })))
}

export function renderAssistant() {
  const main = qs('#app-main')
  if (!main) return

  let state = createState()
  let history = loadAssistantHistory()
  let sessionId = loadAssistantSessionId()
  saveAssistantSessionId(sessionId)
  let modePromise = null
  let controller = null
  let runSeq = 0

  const input = el('textarea', {
    class: 'assistant__input',
    rows: '3',
    maxlength: '2000',
    placeholder: '继续追问，或让我解释当前课程证据中的内容……',
    'aria-label': '课程知识问题',
  })
  const submit = el('button', {
    class: 'assistant-composer__send', type: 'submit', text: '↑', 'aria-label': '发送课程问题', title: '发送',
  })
  const status = el('div', { class: 'assistant__status', role: 'status', 'aria-live': 'polite' })
  const statusSpinner = el('span', { class: 'assistant-status-spinner', 'aria-hidden': 'true' })
  const statusText = el('span', { class: 'assistant-status-text' })
  status.append(statusSpinner, statusText)
  const historySlot = el('div', { class: 'assistant__history-slot' })
  const userSlot = el('div', { class: 'assistant__user-slot' })
  const panelContent = el('div', { class: 'assistant-workspace__panel-body' })
  const answer = el('div', { class: 'assistant__answer-slot' })
  const contextValue = el('span', { text: '0/6' })
  const contextRing = el('button', {
    class: 'assistant-context-ring', type: 'button', 'aria-label': '本次会话上下文 0/6 轮',
    'aria-describedby': 'assistant-context-tip',
  }, [contextValue])
  const modelName = el('span', { class: 'assistant-model-name', text: '未配置模型' })
  const workspace = el('div', { class: 'assistant-workspace', 'data-panel-open': 'false' })
  let syncInsets = () => {}
  let panelPreferences = readUiPreferences()
  let panelHits = []
  const panelClose = el('button', {
    class: 'app-icon-button', type: 'button', text: '×', 'aria-label': '关闭课程依据',
  })
  const panelResizer = el('button', {
    class: 'assistant-workspace__resizer',
    type: 'button',
    role: 'separator',
    'aria-label': '调整课程依据栏宽度',
    'aria-orientation': 'vertical',
    'aria-valuemin': String(PANEL_WIDTH_MIN),
    'aria-valuemax': String(PANEL_WIDTH_MAX),
    'aria-valuenow': String(panelPreferences.assistantPanelWidth),
    title: '拖动调整宽度；双击恢复默认；方向键微调',
  })
  const panel = el('aside', { class: 'assistant-workspace__panel', 'aria-label': '课程证据', 'aria-hidden': 'true' }, [
    panelResizer,
    el('header', { class: 'assistant-workspace__panel-head app-sticky-head' }, [
      el('div', {}, [
        el('h2', { text: '课程证据' }),
        el('p', { text: '教材原文、页码与命中片段。' }),
      ]),
      panelClose,
    ]),
    panelContent,
  ])
  const panelBackdrop = el('div', { class: 'assistant-workspace__backdrop' })
  const openPanel = (hits = state.hits) => {
    if (!hits.length) return
    panelHits = hits
    mount(panelContent, renderEvidencePanel(panelHits))
    workspace.dataset.panelOpen = 'true'
    panel.setAttribute('aria-hidden', 'false')
    panelBackdrop.classList.add('is-open')
    panelClose.focus()
  }
  const closePanel = ({ restoreFocus = false } = {}) => {
    workspace.dataset.panelOpen = 'false'
    panel.setAttribute('aria-hidden', 'true')
    panelBackdrop.classList.remove('is-open')
    panelHits = []
    if (restoreFocus) input.focus()
  }
  panelClose.addEventListener('click', () => closePanel({ restoreFocus: true }))
  panelBackdrop.addEventListener('click', () => closePanel({ restoreFocus: true }))
  workspace.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && workspace.dataset.panelOpen === 'true') closePanel({ restoreFocus: true })
  })

  const setPanelWidth = (value) => {
    panelPreferences = patchUiPreferences(panelPreferences, { assistantPanelWidth: value })
    panelResizer.setAttribute('aria-valuenow', String(panelPreferences.assistantPanelWidth))
  }
  let resizingPanel = false
  const stopPanelResize = () => {
    if (!resizingPanel) return
    resizingPanel = false
    document.body.style.cursor = ''
    window.removeEventListener('pointermove', resizePanel)
    window.removeEventListener('pointerup', stopPanelResize)
    window.removeEventListener('pointercancel', stopPanelResize)
  }
  const resizePanel = (event) => {
    if (!resizingPanel) return
    event.preventDefault()
    setPanelWidth(panel.getBoundingClientRect().right - event.clientX)
  }
  panelResizer.addEventListener('pointerdown', (event) => {
    if (event.pointerType === 'mouse' && event.button !== 0) return
    resizingPanel = true
    panelPreferences = readUiPreferences()
    document.body.style.cursor = 'col-resize'
    window.addEventListener('pointermove', resizePanel)
    window.addEventListener('pointerup', stopPanelResize)
    window.addEventListener('pointercancel', stopPanelResize)
  })
  panelResizer.addEventListener('dblclick', () => setPanelWidth(UI_PREFERENCE_DEFAULTS.assistantPanelWidth))
  panelResizer.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowLeft') {
      event.preventDefault()
      setPanelWidth(panelPreferences.assistantPanelWidth + 16)
    }
    if (event.key === 'ArrowRight') {
      event.preventDefault()
      setPanelWidth(panelPreferences.assistantPanelWidth - 16)
    }
    if (event.key === 'Home') {
      event.preventDefault()
      setPanelWidth(PANEL_WIDTH_MIN)
    }
    if (event.key === 'End') {
      event.preventDefault()
      setPanelWidth(PANEL_WIDTH_MAX)
    }
  })

  const draw = () => {
    submit.disabled = state.phase === 'searching' || state.phase === 'generating'
    status.dataset.assistantState = state.phase
    const busy = state.phase === 'searching' || state.phase === 'generating'
    statusSpinner.hidden = !busy
    status.setAttribute('aria-busy', String(busy))
    const labels = {
      idle: '尚未提问',
      searching: '正在检索课程证据…',
      generating: '证据已锁定，正在生成带引用回答…',
      ok: '回答完成：已完成课程引用校验',
      evidence_only: '仅证据模式：模型不可用',
      partial: '部分完成：请查看缺失项',
      empty: '无课程证据：已拒绝生成',
      unavailable: '课程语料不可用',
      citation_rejected: '引用校验失败：不展示可信回答',
      error: '本轮回答失败',
    }
    statusText.textContent = labels[state.phase] || '状态未知'
    modelName.textContent = endpoint()?.model || '未配置模型'
    const active = state.phase !== 'idle'
    const completedHistory = active && history.at(-1)?.query === state.query ? history.slice(0, -1) : history
    const currentHistory = historyView(completedHistory, { onOpenEvidence: openPanel })
    const currentArtifacts = assistantArtifactList(state.artifacts, {
      onOpenEvidence: () => openPanel(state.hits),
    })
    mount(historySlot, ...(currentHistory ? [currentHistory] : []))
    mount(userSlot, ...(active && state.query
      ? [el('article', { class: 'assistant-message assistant-message--user' }, [el('div', { class: 'assistant-message__body' }, [el('p', { text: state.query })])])]
      : []))
    const activeAnswer = active
      ? el('article', { class: 'assistant-message assistant-message--assistant' }, [
        el('div', { class: 'assistant-message__meta', text: '学习助手 · 课程证据优先' }),
        el('div', { class: 'assistant-message__body' }, [
          renderAnswer(state),
          currentArtifacts,
          el('details', { class: 'assistant-process' }, [
            el('summary', { text: '检索与引用校验过程' }),
            el('p', { class: 'assistant__note', text: statusText.textContent }),
          ]),
        ].filter(Boolean)),
      ])
      : null
    const intro = !active && !history.length
      ? emptyState({
        title: '从课程证据开始提问',
        hint: '例如：贝叶斯公式解决什么问题？全概率公式和贝叶斯公式有什么区别？',
      })
      : null
    mount(answer, ...(activeAnswer ? [activeAnswer] : intro ? [intro] : []))
    contextRing.style.setProperty('--context-progress', String(history.length / HISTORY_LIMIT))
    contextRing.setAttribute('aria-label', `本次会话上下文 ${history.length}/${HISTORY_LIMIT} 轮`)
    contextRing.title = `最近 ${history.length}/${HISTORY_LIMIT} 轮；不展示内部提示词`
    contextValue.textContent = `${history.length}/${HISTORY_LIMIT}`
    if (!state.hits.length && workspace.dataset.panelOpen === 'true') closePanel()
    if (active) window.requestAnimationFrame(() => {
      const thread = qs('.assistant-thread', workspace)
      if (thread) thread.scrollTop = thread.scrollHeight
      syncInsets()
    })
  }

  const remember = (turn) => {
    history = [...history, turn].slice(-HISTORY_LIMIT)
    saveAssistantHistory(history)
  }

  const rememberCurrent = (status, fields = {}) => {
    remember({
      query: state.query, answer: '', citations: [], hits: state.hits,
      artifacts: state.artifacts, status, ...fields,
    })
  }

  const finishAnswer = (token, query) => {
    if (token !== runSeq) return
    if (state.answer.status === 'error') {
      state.phase = 'error'
      rememberCurrent('error', { answer: state.answer.error })
      draw()
      return
    }
    const checked = validateCitations(state.answer.citations, state.hits)
    if (!checked.ok || state.answer.finalAnswer.trim() === CITATION_REJECTED) {
      state.phase = 'citation_rejected'
      state.citationError = state.answer.finalAnswer.trim() === CITATION_REJECTED ? '' : checked.reason
      remember({
        query, answer: '', citations: [], hits: state.hits,
        artifacts: state.artifacts, status: 'citation_rejected',
      })
      draw()
      return
    }
    state.phase = 'ok'
    remember({
      query,
      answer: state.answer.body || state.answer.finalAnswer,
      citations: state.answer.citations,
      hits: state.hits,
      artifacts: state.artifacts,
      status: 'ok',
    })
    draw()
  }

  const finishAgentAnswer = (token, query) => {
    if (token !== runSeq) return
    const status = state.answer.status || 'ok'
    if (status === 'error') {
      state.phase = 'error'
      rememberCurrent('error', { answer: state.answer.error })
      draw()
      return
    }
    if (status === 'citation_rejected' || state.verificationOk === false) {
      state.phase = 'citation_rejected'
      remember({ query, answer: '', citations: [], hits: state.hits, artifacts: state.artifacts, status: 'citation_rejected' })
      draw()
      return
    }
    if (status === 'empty' || status === 'unavailable') {
      state.phase = status
      rememberCurrent(status)
      draw()
      return
    }
    const checked = state.answer.citations.length
      ? validateCitations(state.answer.citations, state.hits)
      : { ok: state.verificationOk !== false, reason: '' }
    if (!checked.ok) {
      state.phase = 'citation_rejected'
      state.citationError = checked.reason
      remember({ query, answer: '', citations: [], hits: state.hits, artifacts: state.artifacts, status: 'citation_rejected' })
      draw()
      return
    }
    state.phase = status === 'evidence_only' ? 'evidence_only' : status === 'partial' ? 'partial' : 'ok'
    remember({
      query,
      answer: state.answer.body || state.answer.finalAnswer,
      citations: state.answer.citations,
      hits: state.hits,
      artifacts: state.artifacts,
      status: state.phase,
    })
    draw()
  }

  const runAgent = async (query) => {
    const token = ++runSeq
    input.value = ''
    controller?.abort()
    controller = new AbortController()
    state = { ...createState(), phase: 'searching', query }
    draw()
    try {
      const result = await stream('/api/assistant/turn', {
        contract_type: 'assistant_turn_request',
        session_id: sessionId,
        message: query,
        page_context: { route: '#/assistant' },
        endpoint: endpoint(),
      }, {
        signal: controller.signal,
        onFrame: (frame) => {
          if (token !== runSeq) return
          recordFrame(state, frame)
          if (frame.type === 'verification.report') {
            state.verificationOk = Boolean(frame.payload?.ok)
          }
          if (frame.type === 'plan' || frame.type === 'tool.call' || frame.type === 'tool.result') {
            state.phase = 'generating'
          }
          draw()
        },
      })
      if (token !== runSeq) return
      if (result.endType === 'error' && state.answer.status !== 'error') {
        state.answer.status = 'error'
        state.answer.error = state.answer.error || 'Agent 回答以 error 终帧结束。'
      }
      finishAgentAnswer(token, query)
    } catch (error) {
      if (token !== runSeq || error?.name === 'AbortError') return
      state.answer.error = `学习助手请求失败：${error?.message || '未知错误'}`
      state.phase = 'error'
      rememberCurrent('error', { answer: state.answer.error })
      draw()
    } finally {
      if (token === runSeq) draw()
    }
  }

  const run = async (queryText) => {
    const query = String(queryText || '').trim()
    if (!query) {
      mount(answer, notice({ message: '请输入课程知识问题。', tone: 'warn' }))
      input.focus()
      return
    }
    const mode = await (modePromise ||= fetchAssistantMode())
    if (mode === 'agent' && qaAvailability(endpoint(), modelKey()).available) {
      await runAgent(query)
      return
    }

    const token = ++runSeq
    input.value = ''
    controller?.abort()
    controller = new AbortController()
    const previous = history[history.length - 1] || null
    const followUp = Boolean(previous && isFollowUp(query))
    state = { ...createState(), phase: 'searching', query }
    draw()

    try {
      const searchQuery = (followUp ? `${previous.query} ${query}` : query).slice(0, 2000)
      const params = new URLSearchParams({ query: searchQuery, limit: String(EVIDENCE_LIMIT) })
      const body = await get(`/api/knowledge/search?${params.toString()}`, { signal: controller.signal })
      if (token !== runSeq) return
      state.searchStatus = String(body?.status || '')
      const retrieved = Array.isArray(body?.hits) ? body.hits : []
      state.hits = followUp ? mergeEvidence(previous.hits, retrieved) : retrieved.slice(0, EVIDENCE_LIMIT)
      const evidenceArtifact = evidenceArtifactFromHits(state.hits)
      state.artifacts = evidenceArtifact ? [evidenceArtifact] : []
      if (!state.hits.length) {
        state.phase = state.searchStatus === 'unavailable' ? 'unavailable' : 'empty'
        rememberCurrent(state.phase)
        draw()
        return
      }

      const availability = qaAvailability(endpoint(), modelKey())
      if (!availability.available) {
        state.phase = 'evidence_only'
        remember({
          query, answer: '', citations: [], hits: state.hits,
          artifacts: state.artifacts, status: 'evidence_only',
        })
        draw()
        return
      }

      state.phase = 'generating'
      draw()
      const baseQuery = followUp ? `围绕上一轮问题“${previous.query}”继续追问：${query}` : query
      const modelQuery = baseQuery.slice(0, 2000)
      const result = await stream('/api/chat', {
        query: modelQuery,
        context: {
          text: evidenceContext(state.hits),
          refs: state.hits.map((hit) => ({ kind: 'corpus', id: hit.cite_id })),
        },
        endpoint: endpoint(),
      }, {
        signal: controller.signal,
        onFrame: (frame) => {
          if (token !== runSeq) return
          recordFrame(state, frame)
          draw()
        },
      })
      if (token !== runSeq) return
      if (result.endType === 'error') {
        state.answer.status = 'error'
        state.answer.error = state.answer.error || '模型回答以 error 终帧结束。'
        state.phase = 'error'
        rememberCurrent('error', { answer: state.answer.error })
        draw()
        return
      }
      finishAnswer(token, query)
    } catch (error) {
      if (token !== runSeq || error?.name === 'AbortError') return
      state.answer.error = `学习助手请求失败：${error?.message || '未知错误'}`
      state.phase = 'error'
      rememberCurrent('error', { answer: state.answer.error })
      draw()
    } finally {
      if (token === runSeq) draw()
    }
  }

  const contextWrap = el('span', { class: 'assistant-context-wrap' }, [
    contextRing,
    el('span', {
      class: 'assistant-context-tip', id: 'assistant-context-tip', role: 'tooltip',
      text: `本次会话保留最近 ${HISTORY_LIMIT} 轮问题与证据摘要；不保存或展示内部提示词。`,
    }),
  ])
  const form = el('form', { class: 'assistant__form' }, [
    input,
    el('div', { class: 'assistant-composer__foot' }, [
      el('div', { class: 'assistant-composer__identity' }, [contextWrap, modelName]),
      el('div', { class: 'assistant-composer__submit-group' }, [status, submit]),
    ]),
  ])
  form.addEventListener('submit', (event) => {
    event.preventDefault()
    void run(input.value)
  })

  const clear = el('button', {
    class: 'button button--primary', type: 'button', text: '＋ 新对话',
    onclick: () => {
      controller?.abort()
      runSeq += 1
      history = []
      clearAssistantHistory()
      sessionId = newAssistantSessionId()
      saveAssistantSessionId(sessionId)
      state = createState()
      input.value = ''
      if (workspace.dataset.panelOpen === 'true') closePanel()
      draw()
      input.focus()
    },
  })

  const head = el('header', { class: 'assistant-head app-sticky-head' }, [
    el('div', { class: 'assistant-head__copy' }, [
      el('h1', { text: '学习助手' }),
      el('p', { text: '当前课程上下文会随每轮请求最小化发送。' }),
    ]),
    el('div', { class: 'assistant-head__actions' }, [clear]),
  ])
  const messages = el('div', { class: 'assistant-thread__content', 'data-assistant-messages': '' }, [
    historySlot,
    userSlot,
    answer,
  ])
  const messageLog = el('div', {
    class: 'assistant-thread__messages', role: 'log', 'aria-live': 'polite', 'aria-label': '课程问答记录',
  }, [messages])
  const thread = el('div', { class: 'assistant-thread' }, [head, messageLog])
  const composer = el('div', { class: 'assistant-composer' }, [form])
  const workspaceMain = el('div', { class: 'assistant-workspace__main' }, [thread, composer])
  syncInsets = () => {
    const composerHeight = composer.getBoundingClientRect().height
    if (!composerHeight) return
    const gutter = Number.parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--layout-page-gutter')) || 0
    workspaceMain.style.setProperty('--assistant-composer-inset', `${Math.ceil(composerHeight + gutter + 12)}px`)
  }
  if (typeof ResizeObserver === 'function') {
    const observer = new ResizeObserver(syncInsets)
    observer.observe(composer)
  }
  window.addEventListener('resize', syncInsets)
  workspace.append(workspaceMain, panel)

  const page = el('section', { class: 'assistant-page', dataset: { block: 'assistant' } }, [workspace, panelBackdrop])

  draw()
  mount(main, page)
  syncInsets()
  window.requestAnimationFrame(syncInsets)
}

register('#/assistant', renderAssistant)
