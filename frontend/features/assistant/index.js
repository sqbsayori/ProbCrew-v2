/** D3-B6.6 综合学习助手：统一对话、工具轨迹与 Artifact 工作区。 */
import { el, mount, qs } from '../../core/dom.js'
import { register } from '../../core/router.js'
import { get, stream } from '../../core/api.js'
import { endpoint, modelKey, user } from '../../core/auth.js'
import { agentMessage, reasoningPreviewLines } from '../../components/agent-chat.js'
import { emptyState } from '../../components/index.js'
import { qaAvailability } from '../../core/model.js'
import {
  clearAssistantHistory,
  createState,
  EVIDENCE_LIMIT,
  evidenceArtifactFromHits,
  HISTORY_LIMIT,
  loadAssistantHistory,
  loadAssistantSessionId,
  mergeEvidence,
  newAssistantSessionId,
  saveAssistantHistory,
  saveAssistantSessionId,
} from './state.js'
import { recordFrame } from './events.js'
import { historyView, renderAssistantTurn } from './conversation.js'
import { renderWorkspaceTab, workspaceBrowserTabs } from './workspace.js'
import { addOrActivateTab, loadWorkspaceState, removeWorkspaceTab, saveWorkspaceState } from './workspace-state.js'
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

const CONTEXT_MAX = 4000
const PANEL_WIDTH_MIN = 320
const PANEL_WIDTH_MAX = 900
const FOLLOW_UP_PATTERN = /^(?:那|这个|这|它|上述|上面|前面|继续|再|还有|两者|二者|它们|其|区别|为什么|怎么|如何|能否|请再|换个说法)/

function normalize(value) {
  return String(value || '').replace(/\s+/g, ' ').trim()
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

async function fetchAssistantMode() {
  try {
    const body = await get('/api/assistant/config', { silent: true })
    return body?.mode === 'agent' ? 'agent' : 'legacy'
  } catch {
    return 'legacy'
  }
}

function phaseLabel(phase, state = null) {
  if (phase === 'generating') {
    if (state?.reasoning?.status === 'thinking') return '正在思考…'
    if (Array.isArray(state?.trace) && state.trace.some((item) => item?.status === 'running')) return '正在调用工具…'
    if (state?.answer?.streaming) return '正在生成回答…'
    return '正在整理回答…'
  }
  return {
    idle: '尚未提问',
    searching: '正在检索课程结果…',
    generating: '正在生成回答…',
    ok: '回答完成',
    evidence_only: '仅工具结果模式',
    partial: '部分完成：请查看缺失项',
    empty: '没有找到可核对的课程结果',
    unavailable: '课程语料不可用',
    citation_rejected: '课程边界校验失败',
    error: '本轮回答失败',
  }[phase] || '状态未知'
}

export function renderAssistant() {
  const main = qs('#app-main')
  if (!main) return

  let state = createState()
  let history = loadAssistantHistory(user()?.user_id)
  let sessionId = loadAssistantSessionId(user()?.user_id)
  let modePromise = null
  let controller = null
  let runSeq = 0
  let streamPaintTimer = null
  let reasoningPaintTimer = null
  let reasoningScrollTimer = null
  let reasoningScrollFrame = null
  const initialWorkspace = loadWorkspaceState(user()?.user_id)
  let workspaceTabs = initialWorkspace.tabs
  let activeWorkspaceTabId = initialWorkspace.activeTabId
  let workspaceOpen = initialWorkspace.open

  saveAssistantSessionId(user()?.user_id, sessionId)

  const input = el('textarea', {
    class: 'assistant__input',
    rows: '3',
    maxlength: '4000',
    placeholder: '继续追问，或让我解释当前课程结果……',
    'aria-label': '课程学习问题',
  })
  const submit = el('button', {
    class: 'assistant-composer__send', type: 'submit', text: '↑', 'aria-label': '发送课程问题', title: '发送',
  })
  const status = el('div', { class: 'assistant__status', role: 'status', 'aria-live': 'polite' })
  const statusSpinner = el('span', { class: 'assistant-status-spinner', 'aria-hidden': 'true' })
  const statusText = el('span', { class: 'assistant-status-text' })
  status.append(statusSpinner, statusText)
  const historySlot = el('div', { class: 'assistant__history-slot' })
  const contextSummaryNote = el('p', { class: 'assistant-context-summary-note', hidden: true })
  const userSlot = el('div', { class: 'assistant__user-slot' })
  const answer = el('div', { class: 'assistant__answer-slot' })
  const contextValue = el('span')
  const contextTip = el('div', { class: 'assistant-context-tip', id: 'assistant-context-tip', role: 'tooltip', hidden: true })
  const contextRing = el('button', {
    class: 'assistant-context-ring', type: 'button', 'aria-label': '查看本轮上下文使用情况',
    'aria-describedby': 'assistant-context-tip', 'aria-expanded': 'false',
  }, [contextValue])
  const contextWrap = el('div', { class: 'assistant-context-wrap' }, [contextRing, contextTip])
  const modelName = el('span', { class: 'assistant-model-name', text: '未配置模型' })
  const workspace = el('div', { class: 'assistant-workspace', 'data-panel-open': 'false' })
  const panelLabel = el('h2', { class: 'assistant-workspace__toolbar-label', text: '资源工作区' })
  const panelTabs = el('div', { class: 'assistant-workspace__tabs-slot' })
  const panelContent = el('div', { class: 'assistant-workspace__panel-body' })
  const panelScroll = el('div', { class: 'assistant-workspace__scroll' }, [panelContent])
  let panelPreferences = readUiPreferences()
  let syncInsets = () => {}

  const panelExpand = el('button', { class: 'app-icon-button', type: 'button', text: '⤢', 'aria-label': '展开本轮产物', title: '展开工作区' })
  const panelCollapse = el('button', { class: 'app-icon-button', type: 'button', text: '›', 'aria-label': '折叠资源工作区', title: '折叠工作区' })
  const panelResizer = el('button', {
    class: 'assistant-workspace__resizer',
    type: 'button',
    role: 'separator',
    'aria-label': '调整本轮产物栏宽度',
    'aria-orientation': 'vertical',
    'aria-valuemin': String(PANEL_WIDTH_MIN),
    'aria-valuemax': String(PANEL_WIDTH_MAX),
    'aria-valuenow': String(panelPreferences.assistantPanelWidth),
    title: '拖动调整宽度；双击恢复默认；方向键微调',
  })
  const panel = el('aside', {
    class: 'assistant-workspace__panel',
    id: 'assistant-resource-panel',
    'aria-label': '本轮产物',
    'aria-hidden': 'true',
  }, [
    panelResizer,
    el('div', { class: 'assistant-workspace__toolbar' }, [
      el('div', { class: 'assistant-workspace__toolbar-head' }, [
        el('div', { class: 'assistant-workspace__toolbar-copy' }, [panelLabel]),
        el('div', { class: 'assistant-workspace__panel-actions' }, [panelExpand, panelCollapse]),
      ]),
      panelTabs,
    ]),
    panelScroll,
  ])
  const panelBackdrop = el('div', { class: 'assistant-workspace__backdrop' })

  let workspaceRenderSignature = ''
  const persistWorkspace = () => saveWorkspaceState(user()?.user_id, {
    tabs: workspaceTabs,
    activeTabId: activeWorkspaceTabId,
    open: workspaceOpen,
  })
  const activeWorkspaceTab = () => workspaceTabs.find((tab) => tab.id === activeWorkspaceTabId) || null
  const collapseWorkspace = ({ restoreFocus = false } = {}) => {
    workspaceOpen = false
    persistWorkspace()
    draw()
    if (restoreFocus) input.focus()
  }
  const openWorkspace = () => {
    workspaceOpen = true
    persistWorkspace()
    draw()
  }
  const openArtifact = (artifact, _artifacts = state.artifacts, resource = null) => {
    if (!artifact) return
    const result = addOrActivateTab(workspaceTabs, artifact, resource)
    if (!result.tab) return
    workspaceTabs = result.tabs
    activeWorkspaceTabId = result.tab.id
    workspaceOpen = true
    persistWorkspace()
    draw()
  }
  const openArtifactFromItem = (artifact, artifacts = state.artifacts, resource = null) => openArtifact(artifact, artifacts, resource)
  const openEvidence = (artifact, evidenceArtifacts = null) => {
    const list = (Array.isArray(evidenceArtifacts) && evidenceArtifacts.length ? evidenceArtifacts : [artifact])
      .filter((item) => item && typeof item === 'object')
    if (!list.length) return
    let tabs = workspaceTabs
    let targetTab = null
    for (const item of list) {
      const result = addOrActivateTab(tabs, item, null)
      tabs = result.tabs
      if (result.tab && !targetTab) targetTab = result.tab
    }
    if (!targetTab) return
    workspaceTabs = tabs
    activeWorkspaceTabId = targetTab.id
    workspaceOpen = true
    persistWorkspace()
    draw()
  }
  const activateTab = (id) => {
    if (!workspaceTabs.some((tab) => tab.id === id)) return
    activeWorkspaceTabId = id
    workspaceOpen = true
    persistWorkspace()
    draw()
  }
  const closeTab = (id) => {
    const index = workspaceTabs.findIndex((tab) => tab.id === id)
    if (index < 0) return
    workspaceTabs = removeWorkspaceTab(workspaceTabs, id)
    if (!workspaceTabs.length) {
      activeWorkspaceTabId = ''
      workspaceOpen = false
    } else if (id === activeWorkspaceTabId) {
      activeWorkspaceTabId = workspaceTabs[Math.min(index, workspaceTabs.length - 1)]?.id || ''
    }
    workspaceRenderSignature = ''
    persistWorkspace()
    draw()
  }
  panelExpand.addEventListener('click', () => {
    const expanded = workspace.dataset.panelExpanded === 'true'
    workspace.dataset.panelExpanded = String(!expanded)
    panelExpand.textContent = expanded ? '⤢' : '↙'
    panelExpand.setAttribute('aria-label', expanded ? '展开本轮产物' : '恢复侧栏')
    panelExpand.title = expanded ? '展开工作区' : '恢复侧栏'
    window.requestAnimationFrame(syncInsets)
  })
  panelCollapse.addEventListener('click', () => collapseWorkspace({ restoreFocus: true }))
  panelBackdrop.addEventListener('click', () => collapseWorkspace({ restoreFocus: true }))
  contextRing.addEventListener('click', () => {
    if (contextTip.hidden) return
    const expanded = contextRing.getAttribute('aria-expanded') === 'true'
    contextRing.setAttribute('aria-expanded', String(!expanded))
    contextTip.style.display = expanded ? 'none' : 'block'
  })
  workspace.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && workspace.dataset.panelOpen === 'true') collapseWorkspace({ restoreFocus: true })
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
    if (event.key === 'ArrowLeft') { event.preventDefault(); setPanelWidth(panelPreferences.assistantPanelWidth + 16) }
    if (event.key === 'ArrowRight') { event.preventDefault(); setPanelWidth(panelPreferences.assistantPanelWidth - 16) }
    if (event.key === 'Home') { event.preventDefault(); setPanelWidth(PANEL_WIDTH_MIN) }
    if (event.key === 'End') { event.preventDefault(); setPanelWidth(PANEL_WIDTH_MAX) }
  })

  const clearReasoningAnimation = () => {
    if (reasoningScrollFrame !== null) {
      cancelAnimationFrame(reasoningScrollFrame)
      reasoningScrollFrame = null
    }
    if (reasoningScrollTimer !== null) {
      clearTimeout(reasoningScrollTimer)
      reasoningScrollTimer = null
    }
    const ticker = qs('[data-reasoning-ticker]', answer)
    const track = qs('[data-reasoning-track]', answer)
    if (ticker) ticker.classList.remove('is-scrolling')
    if (track) {
      while (track.children.length > 2) track.firstElementChild?.remove()
      track.style.transition = 'none'
      window.requestAnimationFrame(() => {
        if (track.isConnected) track.style.transition = ''
      })
    }
  }
  const clearStreamPaint = () => {
    if (streamPaintTimer !== null) {
      clearTimeout(streamPaintTimer)
      streamPaintTimer = null
    }
    if (reasoningPaintTimer !== null) {
      clearTimeout(reasoningPaintTimer)
      reasoningPaintTimer = null
    }
    clearReasoningAnimation()
  }
  const paintStreamingText = (token) => {
    if (token !== runSeq || !state.answer.streaming) return
    const target = qs('[data-streaming-text]', answer)
    if (!target) {
      draw()
      return
    }
    target.textContent = state.answer.body || ''
    const thread = qs('.assistant-thread', workspace)
    if (thread) thread.scrollTop = thread.scrollHeight
  }
  const scheduleStreamingPaint = (token) => {
    if (streamPaintTimer !== null) return
    streamPaintTimer = setTimeout(() => {
      streamPaintTimer = null
      paintStreamingText(token)
    }, 100)
  }
  const reasoningLine = (text) => el('span', { class: 'agent-tool-trace__ticker-line', text })
  const readTickerLines = (ticker) => {
    try {
      const parsed = JSON.parse(ticker?.dataset?.lines || '[]')
      return Array.isArray(parsed) ? parsed.map((line) => String(line)) : []
    } catch {
      return []
    }
  }
  const paintReasoningTicker = (token) => {
    if (token !== runSeq) return
    const ticker = qs('[data-reasoning-ticker]', answer)
    const track = qs('[data-reasoning-track]', answer)
    if (!ticker || !track) return
    const lines = reasoningPreviewLines(state.reasoning?.text || '')
    if (!lines.length) return
    ticker.hidden = false
    const previous = readTickerLines(ticker)
    if (previous.length === lines.length && previous.every((line, index) => line === lines[index])) return
    clearReasoningAnimation()
    const current = [...track.children].map((node) => node.textContent)
    const needsScroll = previous.length === 2
      && lines.length === 2
      && previous[1] === lines[0]
      && current.length === 2
      && current[0] === previous[0]
      && current[1] === previous[1]
    if (needsScroll) {
      track.append(reasoningLine(lines[1]))
      reasoningScrollFrame = window.requestAnimationFrame(() => {
        reasoningScrollFrame = null
        ticker.classList.add('is-scrolling')
        reasoningScrollTimer = setTimeout(() => {
          reasoningScrollTimer = null
          while (track.children.length > 2) track.firstElementChild?.remove()
          ticker.classList.remove('is-scrolling')
          track.style.transition = 'none'
          window.requestAnimationFrame(() => {
            if (track.isConnected) track.style.transition = ''
          })
        }, 220)
      })
    } else {
      mount(track, ...lines.map(reasoningLine))
      ticker.classList.remove('is-scrolling')
      track.style.transition = ''
    }
    ticker.dataset.lines = JSON.stringify(lines)
  }
  const scheduleReasoningPaint = (token) => {
    if (reasoningPaintTimer !== null) return
    reasoningPaintTimer = setTimeout(() => {
      reasoningPaintTimer = null
      paintReasoningTicker(token)
    }, 80)
  }
  const draw = () => {
    const busy = state.phase === 'searching' || state.phase === 'generating'
    submit.disabled = busy
    status.dataset.assistantState = state.phase
    statusSpinner.hidden = !busy
    status.setAttribute('aria-busy', String(busy))
    statusText.textContent = phaseLabel(state.phase, state)
    modelName.textContent = endpoint()?.model || '未配置模型'
    const active = state.phase !== 'idle'
    const showReasoning = Boolean(readUiPreferences().showReasoning)
    const completedHistory = active && history.at(-1)?.query === state.query ? history.slice(0, -1) : history
    const renderedHistory = historyView(completedHistory, {
      onOpenEvidence: openEvidence,
      onOpenArtifact: openArtifactFromItem,
      showReasoning,
    })
    mount(historySlot, ...(renderedHistory ? [renderedHistory] : []))
    mount(userSlot, ...(active && state.query
      ? [agentMessage({ role: 'user', children: [el('p', { text: state.query })] })]
      : []))
    const handleProcessToggle = (open) => {
      if (state.processOpen === open) return
      state.processOpen = open
      state.processTouched = true
    }
    const handleReasoningToggle = (open) => {
      if (!state.reasoning || state.reasoning.open === open) return
      state.reasoning = { ...state.reasoning, open }
    }
    const turn = renderAssistantTurn(state, {
      onOpenEvidence: openEvidence,
      onOpenArtifact: openArtifactFromItem,
      onProcessToggle: handleProcessToggle,
      onReasoningToggle: handleReasoningToggle,
      showReasoning,
    })
    const intro = !active && !history.length
      ? emptyState({
        title: '从课程证据开始提问',
        hint: '例如：贝叶斯公式解决什么问题？全概率公式和贝叶斯公式有什么区别？',
      })
      : null
    mount(answer, ...(turn ? [turn] : intro ? [intro] : []))

    workspace.dataset.panelOpen = String(workspaceOpen)
    panel.setAttribute('aria-hidden', String(!workspaceOpen))
    panelBackdrop.classList.toggle('is-open', workspaceOpen)
    workspaceButton.textContent = workspaceTabs.length ? `资源工作区 ${workspaceTabs.length}` : '资源工作区'
    workspaceButton.setAttribute('aria-expanded', String(workspaceOpen))
    const tab = activeWorkspaceTab()
    panelLabel.textContent = !tab
      ? '资源工作区'
      : ({ evidence: 'RAG 证据', case: '案例', visualization: '可视化', table: '表格' }[tab.kind] || '资源工作区')
    mount(panelTabs, ...(workspaceTabs.length ? [workspaceBrowserTabs(workspaceTabs, activeWorkspaceTabId, {
      onActivate: activateTab,
      onClose: closeTab,
    })] : []))
    const nextSignature = `${workspaceOpen}|${tab?.id || ''}`
    if (nextSignature !== workspaceRenderSignature) {
      workspaceRenderSignature = nextSignature
      mount(panelContent, renderWorkspaceTab(tab))
    }

    const contextUsage = state.contextUsage || null
    const progress = contextUsage?.soft_budget_tokens
      ? Math.min(1, Number(contextUsage.used_tokens || 0) / Number(contextUsage.soft_budget_tokens))
      : 0
    const ringProgress = contextUsage && Number(contextUsage.used_tokens || 0) > 0 ? Math.max(0.01, progress) : progress
    contextRing.style.setProperty('--context-progress', String(ringProgress))
    contextRing.setAttribute('aria-label', contextUsage ? '查看本轮上下文使用情况' : '本轮上下文用量尚未生成')
    contextRing.title = contextUsage ? '本轮上下文使用估算；点击查看来源' : ''
    contextValue.textContent = contextUsage
      ? (progress > 0 && progress < 0.01 ? '<1%' : `${Math.round(progress * 100)}%`)
      : ''
    const hadContextUsage = !contextTip.hidden
    contextTip.hidden = !contextUsage
    if (contextUsage && !hadContextUsage) contextTip.style.display = ''
    if (!contextUsage) {
      contextTip.style.display = 'none'
      contextRing.setAttribute('aria-expanded', 'false')
    }
    contextSummaryNote.hidden = !contextUsage?.summary_updated
    contextSummaryNote.textContent = '更早的对话已整理为结构化摘要，用于保持学习目标、未解决问题和资源引用。'
    if (contextUsage) {
      const sources = contextUsage.sources || {}
      const omitted = Array.isArray(contextUsage.omitted_sources) && contextUsage.omitted_sources.length
        ? `\n省略：${contextUsage.omitted_sources.join('、')}`
        : ''
      contextTip.textContent = `模型窗口约 ${contextUsage.window_tokens || 0} tokens · 本轮估算 ${contextUsage.used_tokens || 0}/${contextUsage.soft_budget_tokens || 0}\n当前问题 ${sources.current_message || 0} · 证据/工具 ${sources.observations || 0} · 最近对话 ${sources.recent_history || 0} · 摘要 ${sources.summary || 0}${omitted}`
    } else {
      contextTip.textContent = ''
    }
    if (active) window.requestAnimationFrame(() => {
      const thread = qs('.assistant-thread', workspace)
      if (thread) thread.scrollTop = thread.scrollHeight
      syncInsets()
    })
  }

  const remember = (turn) => {
    history = [...history, turn].slice(-HISTORY_LIMIT)
    saveAssistantHistory(user()?.user_id, history)
  }
  const rememberCurrent = (status, fields = {}) => {
    remember({
      query: state.query,
      answer: state.answer.body || state.answer.finalAnswer || '',
      citations: [],
      hits: state.hits,
      artifacts: state.artifacts,
      trace: state.trace,
      plan: state.plan,
      plans: state.plans,
      reasoning: state.reasoning,
      contextUsage: state.contextUsage,
      modelStatus: state.modelStatus,
      modelError: state.modelError,
      status,
      ...fields,
    })
  }

  const finishAnswer = (token, query) => {
    if (token !== runSeq) return
    clearStreamPaint()
    const answerStatus = state.answer.status === 'done' ? 'ok' : state.answer.status
    if (answerStatus === 'error') {
      state.phase = 'error'
      rememberCurrent('error', { answer: state.answer.error })
      draw()
      return
    }
    if (answerStatus === 'citation_rejected' || state.verificationOk === false) {
      state.phase = 'citation_rejected'
      rememberCurrent('citation_rejected')
      draw()
      return
    }
    if (answerStatus === 'empty' || answerStatus === 'unavailable') {
      state.phase = answerStatus
      rememberCurrent(answerStatus)
      draw()
      return
    }
    state.phase = answerStatus === 'evidence_only' ? 'evidence_only' : answerStatus === 'partial' ? 'partial' : 'ok'
    remember({
      query,
      answer: state.answer.body || state.answer.finalAnswer || '',
      citations: [],
      hits: state.hits,
      artifacts: state.artifacts,
      trace: state.trace,
      plan: state.plan,
      plans: state.plans,
      reasoning: state.reasoning,
      contextUsage: state.contextUsage,
      modelStatus: state.modelStatus,
      modelError: state.modelError,
      status: state.phase,
    })
    draw()
  }

  const runAgent = async (query) => {
    const token = ++runSeq
    input.value = ''
    controller?.abort()
    clearStreamPaint()
    controller = new AbortController()
    state = { ...createState(), phase: 'searching', query }
    state.processOpen = true
    state.processTouched = false
    draw()
    const available = qaAvailability(endpoint(), modelKey())
    try {
      const result = await stream('/api/assistant/turn', {
        contract_type: 'assistant_turn_request',
        session_id: sessionId,
        message: query,
        page_context: { route: '#/assistant' },
        endpoint: available.available ? endpoint() : null,
        show_reasoning: Boolean(readUiPreferences().showReasoning),
      }, {
        signal: controller.signal,
        modelKey: available.available,
        onFrame: (frame) => {
          if (token !== runSeq) return
          const node = String(frame.payload?.node || '')
          const reasoningNode = node === 'reasoning'
          const wasStreaming = state.answer.streaming
          recordFrame(state, frame)
          if (reasoningNode && frame.type === 'node.start') {
            state.phase = 'generating'
            if (!state.processTouched) state.processOpen = true
            draw()
            return
          }
          if (reasoningNode && frame.type === 'node.delta') {
            state.phase = 'generating'
            if (!qs('[data-reasoning-ticker]', answer)) {
              if (!state.processTouched) state.processOpen = true
              draw()
            }
            scheduleReasoningPaint(token)
            return
          }
          if (reasoningNode && frame.type === 'node.end') {
            state.phase = 'generating'
            state.processOpen = false
            state.processTouched = true
            clearStreamPaint()
            draw()
            return
          }
          if (['plan', 'tool.call', 'tool.result'].includes(frame.type) && !state.processTouched) {
            state.processOpen = true
          }
          if (['plan', 'tool.call', 'tool.result', 'node.delta'].includes(frame.type)) state.phase = 'generating'
          if (frame.type === 'node.delta') {
            if (state.reasoning?.status === 'thinking') {
              state.reasoning = { ...state.reasoning, status: 'done', open: false }
            }
            if (!wasStreaming) {
              if (!state.processTouched) state.processOpen = false
              draw()
            }
            scheduleStreamingPaint(token)
            return
          }
          draw()
        },
      })
      if (token !== runSeq) return
      if (result.endType === 'error' && state.answer.status !== 'error') {
        state.answer.status = 'error'
        state.answer.error = state.answer.error || 'Agent 回答以 error 终帧结束。'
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

  const run = async (queryText) => {
    const query = String(queryText || '').trim()
    if (!query) {
      mount(answer, emptyState({ title: '请输入课程问题', hint: '例如：条件概率和全概率公式有什么区别？' }))
      input.focus()
      return
    }
    const mode = await (modePromise ||= fetchAssistantMode())
    if (mode === 'agent') {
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
        state.modelStatus = 'unavailable'
        state.modelError = availability.code
        rememberCurrent('evidence_only')
        draw()
        return
      }
      state.phase = 'generating'
      draw()
      const baseQuery = followUp ? `围绕上一轮问题“${previous.query}”继续追问：${query}` : query
      const result = await stream('/api/chat', {
        query: baseQuery.slice(0, 2000),
        context: { text: evidenceContext(state.hits), refs: state.hits.map((hit) => ({ kind: 'corpus', id: hit.cite_id })) },
        endpoint: endpoint(),
      }, {
        signal: controller.signal,
        onFrame: (frame) => {
          if (token !== runSeq) return
          recordFrame(state, frame)
          if (['node.delta', 'plan', 'tool.call', 'tool.result'].includes(frame.type)) state.phase = 'generating'
          if (frame.type === 'node.delta') {
            scheduleStreamingPaint(token)
          } else {
            draw()
          }
        },
      })
      if (token !== runSeq) return
      if (result.endType === 'error' && state.answer.status !== 'error') {
        state.answer.status = 'error'
        state.answer.error = state.answer.error || '模型回答以 error 终帧结束。'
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

  const form = el('form', { class: 'assistant__form' }, [
    input,
    el('div', { class: 'assistant-composer__foot' }, [
      el('div', { class: 'assistant-composer__status-group' }, [status]),
      el('div', { class: 'assistant-composer__controls' }, [contextWrap, modelName, submit]),
    ]),
  ])
  form.addEventListener('submit', (event) => { event.preventDefault(); void run(input.value) })

  const clear = el('button', {
    class: 'button button--primary', type: 'button', text: '＋ 新对话',
    onclick: () => {
      controller?.abort()
      clearStreamPaint()
      runSeq += 1
      history = []
      clearAssistantHistory(user()?.user_id)
      sessionId = newAssistantSessionId()
      saveAssistantSessionId(user()?.user_id, sessionId)
      state = createState()
      input.value = ''
      draw()
      input.focus()
    },
  })
  const workspaceButton = el('button', {
    class: 'button button--soft', type: 'button', text: '资源工作区',
    'aria-controls': 'assistant-resource-panel', 'aria-expanded': 'false',
  })
  workspaceButton.addEventListener('click', openWorkspace)
  const head = el('header', { class: 'assistant-head app-sticky-head' }, [
    el('div', { class: 'assistant-head__copy' }, [
      el('h1', { text: '学习助手' }),
      el('p', { text: '当前课程上下文会随每轮请求最小化发送。' }),
    ]),
    el('div', { class: 'assistant-head__actions' }, [workspaceButton, clear]),
  ])
  const messages = el('div', { class: 'assistant-thread__content', 'data-assistant-messages': '' }, [contextSummaryNote, historySlot, userSlot, answer])
  const messageLog = el('div', { class: 'assistant-thread__messages', role: 'log', 'aria-live': 'polite', 'aria-label': '课程问答记录' }, [messages])
  const thread = el('div', { class: 'assistant-thread' }, [head, messageLog])
  const composer = el('div', { class: 'assistant-composer' }, [form])
  const workspaceMain = el('div', { class: 'assistant-workspace__main' }, [thread, composer])
  syncInsets = () => {
    const composerHeight = composer.getBoundingClientRect().height
    if (!composerHeight) return
    const gutter = Number.parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--layout-page-gutter')) || 0
    workspaceMain.style.setProperty('--assistant-composer-inset', `${Math.ceil(composerHeight + gutter + 12)}px`)
  }
  if (typeof ResizeObserver === 'function') new ResizeObserver(syncInsets).observe(composer)
  window.addEventListener('resize', syncInsets)
  workspace.append(workspaceMain, panel)

  const page = el('section', { class: 'assistant-page', dataset: { block: 'assistant' } }, [workspace, panelBackdrop])
  draw()
  mount(main, page)
  syncInsets()
  window.requestAnimationFrame(syncInsets)
}

register('#/assistant', renderAssistant)