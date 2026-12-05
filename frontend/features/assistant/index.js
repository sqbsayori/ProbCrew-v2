/** D3-A 综合学习助手：先检索课程证据，再基于本轮 Evidence Pack 生成回答。 */
import { el, mount, qs } from '../../core/dom.js'
import { register } from '../../core/router.js'
import { get, stream } from '../../core/api.js'
import { endpoint, modelKey } from '../../core/auth.js'
import { emptyState, evidenceCard, notice, renderMixedMath, skeleton } from '../../components/index.js'
import { qaAvailability } from '../../core/model.js'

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
const CITATION_REJECTED = '回答未通过课程引用校验，不能作为有依据的课程回答展示。'
const FOLLOW_UP_PATTERN = /^(?:那|这个|这|它|上述|上面|前面|继续|再|还有|两者|二者|它们|其|区别|为什么|怎么|如何|能否|请再|换个说法)/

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
  }
}

function recordFrame(answer, frame) {
  if (!frame) return
  const payload = frame.payload || {}
  if (frame.type === 'artifact') {
    const artifact = payload.payload || {}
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
  const evidence = new Map(hits.map((hit) => [String(hit.cite_id || ''), normalize(hit.excerpt || hit.snippet)]))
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

function historyView(history) {
  if (!history.length) return null
  return el('div', { class: 'assistant-thread__history' }, history.flatMap((turn) => [
    el('article', { class: 'assistant-message assistant-message--user' }, [
      el('div', { class: 'assistant-message__body' }, [el('p', { text: turn.query })]),
    ]),
    el('article', { class: 'assistant-message assistant-message--assistant' }, [
      el('div', { class: 'assistant-message__meta', text: '学习助手' }),
      el('div', { class: 'assistant-message__body' }, [
        turn.answer ? renderMixedMath(turn.answer) : el('p', { text: '本轮仅保留课程证据。' }),
        el('p', {
          class: 'assistant__note',
          text: turn.status === 'ok'
            ? `已校验 ${turn.citations.length} 条引用`
            : turn.status === 'evidence_only' ? '仅保留了本轮证据' : '本轮回答未通过引用校验',
        }),
      ]),
    ]),
  ]))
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
  return el('div', { class: 'assistant__citations' }, [
    el('h3', { text: '本轮引用校验' }),
    el('ul', {}, state.answer.citations.map((item) => el('li', {}, [
      el('strong', { text: item.cite_id || '—' }),
      el('blockquote', { text: item.quote || '引用摘录缺失' }),
    ]))),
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
  if (state.phase === 'evidence_only') {
    return notice({ message: '证据已检索，但模型端点不可用；当前只展示可核对的课程原文。', tone: 'info' })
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
  if (state.phase !== 'ok' && state.phase !== 'generating') {
    return emptyState({
      title: '从课程证据开始提问',
      hint: '例如：贝叶斯公式解决什么问题？全概率公式和贝叶斯公式有什么区别？',
    })
  }
  return el('div', { class: 'assistant__answer' }, [
    answerBody(state),
    answerSteps(state),
    citationsBlock(state),
  ].filter(Boolean))
}

function renderEvidence(state, openPanel) {
  if (!state.hits.length) return null
  return el('button', {
    class: 'assistant-evidence-summary', type: 'button', onclick: () => openPanel(),
  }, [
    el('span', {}, [
      el('strong', { text: '课程依据（RAG）' }),
      el('span', { class: 'assistant__note', text: '查看页码、标题路径与原文入口' }),
    ]),
    el('span', { class: 'assistant-badge', text: `${state.hits.length} 条` }),
  ])
}

function renderEvidencePanel(state) {
  if (!state.hits.length) return emptyState({ title: '本轮暂无证据', hint: '完成一次课程检索后会在这里展示。' })
  return el('div', { class: 'assistant__evidence-list' }, state.hits.map((hit) => evidenceCard(hit, { collapsed: false })))
}

export function renderAssistant() {
  const main = qs('#app-main')
  if (!main) return

  let state = createState()
  let history = []
  let controller = null
  let runSeq = 0

  const input = el('textarea', {
    class: 'assistant__input',
    rows: '3',
    maxlength: '2000',
    placeholder: '输入课程知识问题，例如：贝叶斯公式解决什么问题？',
    'aria-label': '课程知识问题',
  })
  const submit = el('button', { class: 'button button--primary', type: 'submit', text: '检索并回答' })
  const status = el('div', { class: 'assistant__status', role: 'status', 'aria-live': 'polite' })
  const historySlot = el('div', { class: 'assistant__history-slot' })
  const userSlot = el('div', { class: 'assistant__user-slot' })
  const evidenceSummarySlot = el('div', { class: 'assistant__evidence-summary-slot' })
  const panelContent = el('div', { class: 'assistant-workspace__panel-body' })
  const answer = el('div', { class: 'assistant__answer-slot' })
  const contextRing = el('span', { class: 'assistant-context-ring', tabindex: '0', 'aria-label': '本次会话上下文 0/6 轮' })
  const workspace = el('div', { class: 'assistant-workspace', 'data-panel-open': 'false' })
  const panelClose = el('button', {
    class: 'app-icon-button', type: 'button', text: '×', 'aria-label': '关闭课程依据',
  })
  const panel = el('aside', { class: 'assistant-workspace__panel', 'aria-label': '课程依据', 'aria-hidden': 'true' }, [
    el('header', { class: 'assistant-workspace__panel-head' }, [
      el('div', {}, [el('span', { class: 'assistant__note', text: '本轮证据' }), el('h2', { text: '课程依据（RAG）' })]),
      panelClose,
    ]),
    panelContent,
  ])
  const panelBackdrop = el('div', { class: 'assistant-workspace__backdrop' })
  const openPanel = () => {
    if (!state.hits.length) return
    workspace.dataset.panelOpen = 'true'
    panel.setAttribute('aria-hidden', 'false')
    panelBackdrop.classList.add('is-open')
    panelClose.focus()
  }
  const closePanel = ({ restoreFocus = false } = {}) => {
    workspace.dataset.panelOpen = 'false'
    panel.setAttribute('aria-hidden', 'true')
    panelBackdrop.classList.remove('is-open')
    if (restoreFocus) input.focus()
  }
  panelClose.addEventListener('click', () => closePanel({ restoreFocus: true }))
  panelBackdrop.addEventListener('click', () => closePanel({ restoreFocus: true }))
  workspace.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && workspace.dataset.panelOpen === 'true') closePanel({ restoreFocus: true })
  })

  const draw = () => {
    submit.disabled = state.phase === 'searching' || state.phase === 'generating'
    status.dataset.assistantState = state.phase
    const labels = {
      idle: '尚未提问',
      searching: '正在检索课程证据…',
      generating: '证据已锁定，正在生成带引用回答…',
      ok: '回答完成：已完成课程引用校验',
      evidence_only: '仅证据模式：模型不可用',
      empty: '无课程证据：已拒绝生成',
      unavailable: '课程语料不可用',
      citation_rejected: '引用校验失败：不展示可信回答',
      error: '本轮回答失败',
    }
    status.textContent = labels[state.phase] || '状态未知'
    const active = state.phase !== 'idle'
    const completedHistory = active && history.at(-1)?.query === state.query ? history.slice(0, -1) : history
    const currentHistory = historyView(completedHistory)
    const currentEvidence = renderEvidence(state, openPanel)
    mount(historySlot, ...(currentHistory ? [currentHistory] : []))
    mount(userSlot, ...(active && state.query
      ? [el('article', { class: 'assistant-message assistant-message--user' }, [el('div', { class: 'assistant-message__body' }, [el('p', { text: state.query })])])]
      : []))
    mount(answer, active
      ? el('article', { class: 'assistant-message assistant-message--assistant' }, [
        el('div', { class: 'assistant-message__meta', text: '学习助手 · 课程证据优先' }),
        el('div', { class: 'assistant-message__body' }, [
          renderAnswer(state),
          el('details', { class: 'assistant-process' }, [
            el('summary', { text: '检索与引用校验过程' }),
            el('p', { class: 'assistant__note', text: status.textContent }),
          ]),
        ]),
      ])
      : emptyState({
        title: '从课程证据开始提问',
        hint: '例如：贝叶斯公式解决什么问题？全概率公式和贝叶斯公式有什么区别？',
      }))
    mount(evidenceSummarySlot, ...(currentEvidence ? [currentEvidence] : []))
    mount(panelContent, renderEvidencePanel(state))
    contextRing.style.setProperty('--context-progress', String(history.length / HISTORY_LIMIT))
    contextRing.setAttribute('aria-label', `本次会话上下文 ${history.length}/${HISTORY_LIMIT} 轮`)
    contextRing.title = `最近 ${history.length}/${HISTORY_LIMIT} 轮；不展示内部提示词`
    if (!state.hits.length && workspace.dataset.panelOpen === 'true') closePanel()
  }

  const remember = (turn) => {
    history = [...history, turn].slice(-HISTORY_LIMIT)
  }

  const finishAnswer = (token, query) => {
    if (token !== runSeq) return
    if (state.answer.status === 'error') {
      state.phase = 'error'
      draw()
      return
    }
    const checked = validateCitations(state.answer.citations, state.hits)
    if (!checked.ok || state.answer.finalAnswer.trim() === CITATION_REJECTED) {
      state.phase = 'citation_rejected'
      state.citationError = state.answer.finalAnswer.trim() === CITATION_REJECTED ? '' : checked.reason
      remember({ query, answer: '', citations: [], hits: state.hits, status: 'citation_rejected' })
      draw()
      return
    }
    state.phase = 'ok'
    remember({
      query,
      answer: state.answer.body || state.answer.finalAnswer,
      citations: state.answer.citations,
      hits: state.hits,
      status: 'ok',
    })
    draw()
  }

  const run = async (queryText) => {
    const query = String(queryText || '').trim()
    if (!query) {
      mount(answer, notice({ message: '请输入课程知识问题。', tone: 'warn' }))
      input.focus()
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
      if (!state.hits.length) {
        state.phase = state.searchStatus === 'unavailable' ? 'unavailable' : 'empty'
        draw()
        return
      }

      const availability = qaAvailability(endpoint(), modelKey())
      if (!availability.available) {
        state.phase = 'evidence_only'
        remember({ query, answer: '', citations: [], hits: state.hits, status: 'evidence_only' })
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
          recordFrame(state.answer, frame)
          draw()
        },
      })
      if (token !== runSeq) return
      if (result.endType === 'error') {
        state.answer.status = 'error'
        state.answer.error = state.answer.error || '模型回答以 error 终帧结束。'
        state.phase = 'error'
        draw()
        return
      }
      finishAnswer(token, query)
    } catch (error) {
      if (token !== runSeq || error?.name === 'AbortError') return
      state.answer.error = `学习助手请求失败：${error?.message || '未知错误'}`
      state.phase = 'error'
      draw()
    } finally {
      if (token === runSeq) draw()
    }
  }

  const form = el('form', { class: 'assistant__form' }, [
    el('div', { class: 'assistant-composer__row' }, [input, submit]),
  ])
  form.addEventListener('submit', (event) => {
    event.preventDefault()
    void run(input.value)
  })

  const clear = el('button', {
    class: 'button', type: 'button', text: '新会话',
    onclick: () => {
      controller?.abort()
      runSeq += 1
      history = []
      state = createState()
      input.value = ''
      if (workspace.dataset.panelOpen === 'true') closePanel()
      draw()
      input.focus()
    },
  })

  workspace.append(
    el('div', { class: 'assistant-workspace__main' }, [
      el('div', { class: 'assistant-thread', 'aria-live': 'polite' }, [
        historySlot,
        userSlot,
        answer,
        evidenceSummarySlot,
      ]),
      el('div', { class: 'assistant-composer' }, [
        form,
        el('div', { class: 'assistant-composer__meta' }, [
          status,
          el('span', { class: 'assistant-context-wrap' }, [
            contextRing,
            el('span', { class: 'assistant-context-tip', text: `本次会话保留最近 ${HISTORY_LIMIT} 轮问题与证据摘要；不保存或展示内部提示词。` }),
          ]),
        ]),
        el('p', { class: 'assistant__note', text: '这里只处理课程知识问答；没有课程证据时不会生成可信回答。' }),
      ]),
    ]),
    panel,
  )

  const page = el('section', { class: 'page assistant-page' }, [
    el('header', { class: 'page__header' }, [
      el('div', { class: 'page__titles' }, [
        el('h1', { class: 'page__title', text: '学习助手' }),
        el('p', { class: 'page__subtitle', text: '专注课程知识问答 · 每个回答都核对教材依据' }),
      ]),
      el('div', { class: 'page__toolbar' }, [
        clear,
        el('a', { class: 'button', href: '#/knowledge', text: '查看知识点' }),
        el('a', { class: 'button', href: '#/settings?tab=model', text: '模型设置' }),
      ]),
    ]),
    workspace,
    panelBackdrop,
  ])

  draw()
  mount(main, page)
}

register('#/assistant', renderAssistant)
