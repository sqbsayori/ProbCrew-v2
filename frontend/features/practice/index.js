/**
 * 刷题页（W2 · 人四）
 * ==================
 * 只调用契约规定的接口；后端未就绪时显式降级为契约示例，不假装已拿到真实数据。
 */
import { el, mount, qs } from '../../core/dom.js'
import { register, navigate } from '../../core/router.js'
import { get, post, stream } from '../../core/api.js'
import { endpoint, modelKey } from '../../core/auth.js'
import {
  hitlActionLabel,
  hitlDoneMessage,
  hitlRequestBody,
  hitlResolutionMessage,
  hitlStatusLabel,
  normalizeHitlOptions,
  qaAvailability,
} from './hitl.js'
import { absorbAnswerFrame, card, emptyState, notice, renderAnswerResult, searchBar, skeleton, table } from '../../components/index.js'
import { knowledgeLabel, loadKnowledgeNodes, resolveKnowledgeQuery } from '../../core/knowledge.js'
import { renderWrongReview } from './wrong-review.js'

if (!document.querySelector('link[data-practice-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet',
    href: '/features/practice/styles.css',
    dataset: { practiceStyle: 'true' },
  }))
}

const FALLBACK_PROBLEMS = [
  {
    prob_id: 'prob_bayes_0012',
    stem: '某病发病率 1%，检测灵敏度 90%、特异度 90%，检出阳性者患病的概率是多少？',
    kc_ids: ['kc_bayes', 'kc_conditional_prob'],
    pt_id: 'pt_bayes_forward',
    answer_kind: 'value',
    difficulty: 3,
  },
  {
    prob_id: 'prob_expect_0007',
    stem: '某随机变量 X 的密度函数为 f(x)=2x（0<x<1），求 E(X)。',
    kc_ids: ['kc_random_variable', 'kc_expectation'],
    pt_id: 'pt_expectation_integral',
    answer_kind: 'value',
    difficulty: 2,
  },
]

const KC_LABELS = {
  kc_bayes: '贝叶斯公式',
  kc_conditional_prob: '条件概率',
  kc_conditional_probability: '条件概率',
  kc_random_variable: '随机变量',
  kc_expectation: '数学期望',
}

let renderSeq = 0
let mainEl = null
let state = null
let sessionCache = null
let activeChatAbort = null

function compact(values) {
  return values.filter(Boolean)
}

function sessionId() {
  if (sessionCache) return sessionCache
  const key = 'dsh.practice_session'
  sessionCache = sessionStorage.getItem(key)
  if (!sessionCache) {
    sessionCache = typeof crypto?.randomUUID === 'function'
      ? `ses_${crypto.randomUUID()}`
      : `ses_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`
    sessionStorage.setItem(key, sessionCache)
  }
  return sessionCache
}

function kcLabel(kc) {
  return knowledgeLabel(state?.knowledge || [], kc)
}

function problemId(item) {
  return item?.prob_id || item?.item_id || ''
}

function problemStem(item) {
  return item?.stem || item?.problem?.stem || item?.item?.stem || '题目内容暂不可用'
}

function problemKcs(item) {
  return Array.isArray(item?.kc_ids) ? item.kc_ids : []
}

function problemAnswerKind(item) {
  return item?.answer_kind === 'text' ? '文字结论' : '数值 / 闭式表达式'
}

function fallbackMessage(error) {
  if (error?.status === 404) return '题库与判定接口尚未就绪（属 W2 · 后端与数据）；当前显示契约示例，接口接通后自动加载真实题目。'
  return `题目加载失败：${error?.message || '未知错误'}。当前显示契约示例。`
}

function operationMessage(error, operation) {
  if (error?.status === 404) return `${operation}接口尚未就绪（属 W2 · 后端与数据）。`
  return `${operation}失败：${error?.message || '未知错误'}`
}

function practiceHref(item, kc) {
  const query = new URLSearchParams()
  if (problemId(item)) query.set('item', problemId(item))
  if (kc) query.set('kc', kc)
  return `#/practice?${query.toString()}`
}

function draw() {
  if (!mainEl || !state) return
  mount(mainEl, buildPracticeContent(state))
}

function practiceTabHref(view, kc) {
  const query = new URLSearchParams()
  if (view === 'wrong') query.set('view', 'wrong')
  if (kc) query.set('kc', kc)
  const suffix = query.toString()
  return `#/practice${suffix ? `?${suffix}` : ''}`
}

function practiceHeader(view) {
  const subtitle = view === 'wrong'
    ? '按知识点复习错题 · 筛选 · 重做'
    : '按知识点刷题 · 作答 · 提示 · 判定与依据'
  return el('header', { class: 'practice-head page-standard-head app-sticky-head' }, [
    el('div', { class: 'page-standard-head__copy practice-head__copy' }, [
      el('h1', { text: '练习' }),
      el('p', { text: subtitle }),
    ]),
  ])
}

function practiceTabs(view, kc) {
  const tab = (key, label) => el('button', {
    class: view === key ? 'button button--primary' : 'button',
    type: 'button',
    text: label,
    'aria-pressed': String(view === key),
    onclick: () => navigate(practiceTabHref(key, kc)),
  })
  return el('nav', { class: 'page-action-tabs practice-tabs', 'aria-label': '练习视图' }, [
    tab('practice', '刷题'),
    tab('wrong', '错题'),
  ])
}

function practiceSearch(view, kc, nodes) {
  const current = (nodes || []).find((node) => node.kc_id === kc)
  const input = el('input', {
    class: 'ui-input practice-filter__input',
    type: 'search',
    list: 'practice-kc-options',
    placeholder: '搜索知识点，例如“贝叶斯”或“条件”',
    value: current?.name || '',
    'aria-label': '按知识点检索练习',
  })
  const options = el('datalist', { id: 'practice-kc-options' }, (nodes || []).map((node) => el('option', {
    value: node.name,
    label: `第${node.chapter}章`,
  })))
  const feedback = el('p', { class: 'practice-filter__feedback', role: 'status', 'aria-live': 'polite', hidden: true })
  const showFeedback = (message = '') => {
    feedback.hidden = !message
    feedback.textContent = message
  }
  const form = searchBar({
    input,
    action: el('button', { class: 'button button--primary', type: 'submit', text: '检索' }),
    className: 'practice-search',
    onSubmit: (value) => {
      const raw = String(value || '').trim()
      if (!raw) {
        showFeedback()
        navigate(practiceTabHref(view, ''))
        return
      }
      const resolved = resolveKnowledgeQuery(nodes || [], raw)
      if (!resolved.selected) {
        showFeedback(`未找到知识点“${raw}”，请从候选名称中选择。`)
        return
      }
      showFeedback()
      navigate(practiceTabHref(view, resolved.selected.kc_id))
    },
  })
  return el('div', { class: 'practice-search-wrap' }, [form, options, feedback])
}

function buildPracticeShell(view, kc, nodes, content) {
  return el('section', { class: 'page-shell practice-page', dataset: { block: 'practice-shell' } }, [
    practiceHeader(view),
    practiceTabs(view, kc),
    practiceSearch(view, kc, nodes),
    content,
  ])
}

function buildProblemList() {
  return table({
    columns: [
      {
        key: 'stem',
        label: '题目',
        render: (row) => el('a', {
          class: 'practice-problem-link',
          href: practiceHref(row, state.kc),
          text: problemStem(row),
        }),
      },
      {
        key: 'kc_ids',
        label: '知识点',
        render: (row) => problemKcs(row).map(kcLabel).join('、') || '未标注',
      },
      { key: 'difficulty', label: '难度', render: (row) => `${row.difficulty ?? '—'}/5` },
    ],
    rows: state.problems,
    empty: '暂无题目',
  })
}

function buildProblem() {
  if (!state.selected) return emptyState({ title: '请选择一道题', hint: '从左侧题目列表中选择，或按知识点筛选。' })
  const item = state.selected
  const meta = el('div', { class: 'practice-meta' }, [
    el('span', { class: 'practice-badge', text: `题型：${item.pt_id || '未提供'}` }),
    el('span', { class: 'practice-badge', text: `答案类型：${problemAnswerKind(item)}` }),
    el('span', { class: 'practice-badge', text: `难度：${item.difficulty ?? '—'}/5` }),
    ...problemKcs(item).map((kc) => el('span', { class: 'practice-badge', text: kcLabel(kc) })),
  ])
  return el('div', { class: 'practice-problem' }, [
    el('p', { class: 'practice-problem__stem', text: problemStem(item) }),
    meta,
  ])
}

function buildAnswer() {
  const unavailable = state.backendUnavailable
  const area = el('textarea', {
    class: 'practice-answer',
    maxlength: 200,
    placeholder: '输入答案，支持文字或 LaTeX；提交后才会看到解析。',
    disabled: unavailable || state.loading,
  })
  area.value = state.answer
  area.addEventListener('input', () => { state.answer = area.value })

  const submit = el('button', {
    class: 'button button--primary',
    type: 'button',
    text: state.loading ? '提交中…' : '提交作答',
    disabled: unavailable || state.loading || !state.selected,
  })
  submit.addEventListener('click', submitAnswer)

  const hint = el('button', {
    class: 'button',
    type: 'button',
    text: state.loading ? '处理中…' : '获取提示',
    disabled: unavailable || state.loading || !state.selected,
  })
  hint.addEventListener('click', requestHint)

  return el('div', {}, [
    area,
    el('div', { class: 'practice-actions' }, [submit, hint]),
  ])
}

function buildHints() {
  if (!state.hints.length) return emptyState({
    title: '还没有使用提示',
    hint: '每次点击只会请求下一级提示；未提交前不会返回完整解析。',
  })
  return el('div', { class: 'practice-hints' }, state.hints.map((hint) => (
    el('p', { class: 'practice-hint', text: `第 ${hint.level} 级（本次已用 ${hint.hint_used} 次）：${hint.content}` })
  )))
}

function buildResult() {
  const result = state.result
  if (!result) return emptyState({ title: '尚未提交', hint: '提交后才能看到判定结果与依据。' })
  if (result.graded === false) return notice({ message: result.message || '该题需人工判定。', tone: 'warn' })
  const lines = [
    el('p', { class: 'practice-result__line', text: result.correct ? '判定：正确' : '判定：错误' }),
    el('p', { class: 'practice-result__line', text: `本题第 ${result.attempt_no} 次作答；本次使用提示 ${result.hint_used} 次。` }),
  ]
  if (result.mistake_matched && result.mistake_id) {
    lines.push(el('p', { class: 'practice-result__line', text: `错因：${result.mistake_id}` }))
  }
  const solution = result.solution
  if (solution?.steps?.length) {
    lines.push(el('ol', { class: 'practice-solution' }, solution.steps.map((step) => el('li', {}, compact([
      step.explanation ? el('span', { text: step.explanation }) : null,
      step.formula ? el('span', { class: 'practice-solution__formula', text: step.formula }) : null,
    ])))))
  }
  if (solution?.explanation) lines.push(el('p', { class: 'practice-result__line', text: solution.explanation }))
  if (!result.correct) lines.push(el('p', { class: 'practice-result__line' }, [
    el('a', { class: 'practice-problem-link', href: '#/practice?view=wrong', text: '查看错题复习' }),
  ]))
  return el('div', { class: 'practice-result' }, lines)
}


function stopChat() {
  if (activeChatAbort) {
    activeChatAbort.abort()
    activeChatAbort = null
  }
  if (state?.chat) {
    const hadPendingHitl = Boolean(state.chat.pendingHitl)
    state.chat.status = 'error'
    state.chat.pendingHitl = null
    if (hadPendingHitl) state.chat.hitlStatus = 'aborted'
    state.chat.error = '已停止本次答疑。'
    draw()
  }
}

/** 把 HITL 状态从事件流同步到页面状态；按钮集合始终保留服务端原值。 */
function recordChatFrame(chat, frame) {
  const type = frame?.type
  const payload = frame?.payload || {}
  chat.frames.push(frame)
  absorbAnswerFrame(chat, frame)
  if (type === 'run.start') {
    chat.runId = typeof payload.run_id === 'string' ? payload.run_id : ''
  } else if (type === 'hitl.request') {
    const options = normalizeHitlOptions(payload.options)
    chat.pendingHitl = {
      hitlId: typeof payload.hitl_id === 'string' ? payload.hitl_id : '',
      node: typeof payload.node === 'string' ? payload.node : '',
      options,
      error: '',
    }
    chat.hitlStatus = 'pending'
    chat.hitlAction = ''
    chat.hitlDraft = typeof payload.draft === 'string' ? payload.draft : ''
  } else if (type === 'hitl.resolved') {
    const action = typeof payload.action === 'string' ? payload.action : ''
    chat.pendingHitl = null
    chat.hitlSubmitting = false
    chat.hitlAction = action
    chat.hitlStatus = action === 'continue_uncertain'
      ? 'continued'
      : action === 'cancel'
        ? 'cancelled'
        : action === 'timeout'
          ? 'timed_out'
          : 'resolved'
  }
}

function hitlErrorMessage(error) {
  if (error?.status === 404) return '人工确认已失效：该运行不存在或不属于当前账户。'
  if (error?.status === 409) return `人工确认状态不允许该动作${error?.message ? `：${error.message}` : '。'}`
  return `人工确认提交失败：${error?.message || '未知错误'}`
}

async function submitHitl(action) {
  const chat = state?.chat
  const pending = chat?.pendingHitl
  if (!chat?.runId || !pending || chat.hitlSubmitting) return
  let body
  try {
    body = hitlRequestBody(action, chat.hitlDraft, pending.options)
  } catch (error) {
    pending.error = error?.message || '无效的人工确认动作。'
    draw()
    return
  }
  chat.hitlSubmitting = true
  pending.error = ''
  draw()
  try {
    await post(`/api/runs/${encodeURIComponent(chat.runId)}/hitl`, body)
    if (state?.chat === chat && chat.pendingHitl === pending) {
      chat.hitlStatus = 'submitting'
      chat.hitlAction = action
    }
  } catch (error) {
    if (state?.chat === chat && chat.pendingHitl === pending) {
      pending.error = hitlErrorMessage(error)
    }
  } finally {
    chat.hitlSubmitting = false
    if (state?.chat === chat) draw()
  }
}

function renderChatFrame(frame) {
  const payload = frame?.payload || {}
  const type = frame?.type || 'unknown'
  const body = []
  if (type === 'run.start') {
    body.push(el('span', { text: `答疑已开始（run_id：${payload.run_id || '—'}）` }))
  } else if (type === 'context.resolved') {
    body.push(el('span', { text: payload.context ? '已带入当前题目上下文。' : `未带入上下文${payload.reason ? `：${payload.reason}` : ''}。` }))
  } else if (type === 'plan') {
    body.push(el('span', { text: `计划：${payload.intent || '—'}${Array.isArray(payload.steps) ? `（${payload.steps.length} 步）` : ''}` }))
  } else if (type === 'node.start') {
    body.push(el('span', { text: `开始处理：${payload.label || payload.node || '—'}` }))
  } else if (type === 'node.delta') {
    body.push(el('p', { class: 'practice-chat__delta', text: payload.text || '' }))
  } else if (type === 'tool.call') {
    body.push(el('span', { text: `调用工具：${payload.tool || '—'}` }))
  } else if (type === 'tool.result') {
    body.push(el('span', { text: `工具 ${payload.tool || '—'}：${payload.ok ? '成功' : `失败${payload.reason ? `（${payload.reason}）` : ''}`}` }))
    if (payload.tool === 'retrieval' && Array.isArray(payload.data?.hits)) {
      body.push(el('span', { text: `命中课程证据 ${payload.data.hits.length} 条` }))
    }
  } else if (type === 'artifact') {
    const artifact = payload.payload || {}
    body.push(el('span', { text: `产物：${payload.kind || 'artifact'}${artifact.title ? ` · ${artifact.title}` : ''}` }))
    if (payload.kind === 'decomposition' && (artifact.known || artifact.asked)) {
      body.push(el('dl', { class: 'practice-decomposition' }, [
        el('dt', { text: '已知' }),
        el('dd', { text: artifact.known || '—' }),
        el('dt', { text: '所求' }),
        el('dd', { text: artifact.asked || '—' }),
        el('dt', { text: '适用模型' }),
        el('dd', { text: artifact.model_id || '未匹配模型' }),
      ]))
      if (!artifact.model_id && artifact.note) {
        body.push(el('p', { class: 'practice-chat__delta', text: artifact.note }))
      }
    }
    if (Array.isArray(artifact.steps)) {
      body.push(el('ol', { class: 'practice-chat__steps' }, artifact.steps.map((step) => el('li', {}, compact([
        step.explanation ? el('span', { text: step.explanation }) : null,
        step.formula ? el('span', { class: 'practice-solution__formula', text: step.formula }) : null,
      ])))))
    }
    if (payload.kind === 'cite' && Array.isArray(artifact.items)) {
      body.push(el('ul', { class: 'practice-chat__steps' }, artifact.items.map((item) => el('li', {}, [
        el('strong', { text: `课程来源 ${item.cite_id || '—'}` }),
        item.quote ? el('p', { class: 'practice-chat__delta', text: item.quote }) : null,
      ].filter(Boolean)))))
    }
  } else if (type === 'node.end') {
    body.push(el('span', { text: `处理结束：${payload.node || '—'}（${payload.ok ? '成功' : '失败'}）` }))
  } else if (type === 'verification.report') {
    const report = payload.report || {}
    body.push(el('span', { text: `验证：${report.levelLabel || report.level || '未报告'}${payload.ok ? ' · 通过' : ' · 未通过'}` }))
    if (payload.summary) body.push(el('p', { class: 'practice-chat__delta', text: payload.summary }))
  } else if (type === 'hitl.request') {
    const options = normalizeHitlOptions(payload.options)
    body.push(el('span', { text: `人工确认挂起${payload.node ? `（节点：${payload.node}）` : ''}。` }))
    if (payload.draft) body.push(el('p', { class: 'practice-chat__delta', text: `待确认草稿：${payload.draft}` }))
    body.push(el('span', { text: `服务端提供 ${options.length} 个动作；按钮由 options 动态生成。` }))
  } else if (type === 'hitl.resolved') {
    body.push(el('span', { text: hitlResolutionMessage(payload) }))
    if (payload.final) body.push(el('p', { class: 'practice-chat__delta', text: `人工确认稿：${payload.final}` }))
  } else if (type === 'done') {
    body.push(el('strong', { text: hitlDoneMessage(payload.status, state?.chat?.hitlAction) }))
    if (payload.final_answer) body.push(el('p', { class: 'practice-chat__delta', text: `最终回答：${payload.final_answer}` }))
  } else if (type === 'error') {
    body.push(el('strong', { text: `错误：${payload.code || 'error'}${payload.message ? ` · ${payload.message}` : ''}` }))
  } else {
    return null
  }
  return el('li', { class: 'practice-chat__event', dataset: { chatType: type } }, [
    el('span', { class: 'practice-chat__type', text: `#${frame?.seq ?? '—'} ${type}` }),
    ...body,
  ])
}

function modelErrorMessage(code) {
  if (code === 'model_key_missing') return '还没有配置模型凭据，请先到设置页填写 Key。'
  if (code === 'model_key_invalid') return '模型凭据无效或已被撤销，请到设置页重新填写。'
  if (code === 'model_unreachable') return '模型端点暂不可达或响应无效，可稍后重试。'
  if (code === 'model_quota_exceeded') return '模型额度不足或欠费；费用由凭据持有人承担。'
  return ''
}

async function startChat() {
  if (!state?.selected || state.chat.status === 'running') return
  const availability = qaAvailability(endpoint(), modelKey())
  if (!availability.available) {
    state.chat.error = availability.message
    state.chat.errorCode = availability.code
    draw()
    return
  }
  const configuredEndpoint = endpoint()
  const query = state.chat.query.trim()
  if (!query) {
    state.chat.error = '请先输入要问的问题。'
    state.chat.errorCode = ''
    draw()
    return
  }

  const controller = new AbortController()
  const chatState = state.chat
  activeChatAbort = controller
  chatState.frames = []
  chatState.status = 'running'
  chatState.error = ''
  chatState.errorCode = ''
  chatState.runId = ''
  chatState.pendingHitl = null
  chatState.hitlStatus = 'idle'
  chatState.hitlAction = ''
  chatState.hitlDraft = ''
  chatState.hitlSubmitting = false
  draw()

  try {
    const result = await stream('/api/chat', {
      query,
      context: {
        text: problemStem(state.selected),
        refs: [{ kind: 'problem', id: problemId(state.selected) }],
      },
      endpoint: configuredEndpoint,
    }, {
      signal: controller.signal,
      onFrame: (frame) => {
        recordChatFrame(chatState, frame)
        if (state?.chat === chatState) draw()
      },
    })
    if (state?.chat === chatState) {
      chatState.status = result.endType === 'done' ? 'done' : 'error'
      if (result.endType === 'error') {
        const end = [...chatState.frames].reverse().find((frame) => frame?.type === 'error')
        chatState.errorCode = end?.payload?.code || ''
        chatState.error = modelErrorMessage(chatState.errorCode) || '答疑流返回了 error 终帧。'
      }
    }
  } catch (error) {
    if (state?.chat === chatState) {
      chatState.status = 'error'
      chatState.errorCode = error?.code || ''
      if (error?.name === 'AbortError' && chatState.hitlStatus !== 'idle') {
        chatState.pendingHitl = null
        chatState.hitlStatus = 'aborted'
      } else if (chatState.pendingHitl && chatState.hitlStatus === 'submitting') {
        // POST 已成功但流式收口中断：保留成功提交的状态，不把面板永久锁在“提交中”。
        chatState.pendingHitl = null
        chatState.hitlStatus = 'resolved'
      }
      chatState.error = error?.name === 'AbortError'
        ? '已停止本次答疑。'
        : modelErrorMessage(error?.code) || `答疑失败：${error?.message || '未知错误'}`
    }
  } finally {
    if (activeChatAbort === controller) activeChatAbort = null
    if (state?.chat === chatState) draw()
  }
}

function buildHitlPanel() {
  const chat = state.chat
  const pending = chat.pendingHitl
  if (pending) {
    const submitting = chat.hitlSubmitting || chat.hitlStatus === 'submitting'
    const draft = el('textarea', {
      class: 'practice-hitl__draft',
      maxlength: 8000,
      placeholder: '可在此修改人工确认稿；留空则沿用服务端草稿。',
      disabled: submitting,
    })
    draft.value = chat.hitlDraft
    draft.addEventListener('input', () => { chat.hitlDraft = draft.value })

    const buttons = pending.options.map((action) => el('button', {
      class: action === 'cancel' ? 'button' : 'button button--primary',
      type: 'button',
      text: submitting ? '提交中…' : hitlActionLabel(action),
      disabled: submitting,
      dataset: { hitlAction: action },
      onclick: () => submitHitl(action),
    }))
    return el('section', {
      class: 'practice-hitl practice-hitl--pending',
      role: 'status',
      'aria-live': 'polite',
      dataset: { hitlState: chat.hitlStatus === 'submitting' ? 'submitting' : 'pending' },
    }, [
      el('h3', { class: 'practice-hitl__title', text: '人工确认挂起' }),
      el('p', { class: 'practice-hitl__message', text: '验证重算后仍不确定。选择服务端提供的动作后，本次答疑才会继续收口；等待过久会进入“超时”。' }),
      el('p', { class: 'practice-hitl__meta', text: `状态：${hitlStatusLabel(chat.hitlStatus)}${pending.node ? ` · 节点：${pending.node}` : ''}${pending.hitlId ? ` · hitl_id：${pending.hitlId}` : ''}` }),
      draft,
      el('div', { class: 'practice-hitl__options' }, buttons.length ? buttons : [
        el('p', { class: 'practice-hitl__message', text: '服务端没有下发可用动作，当前只能等待超时。' }),
      ]),
      pending.error ? notice({ message: pending.error, tone: 'danger' }) : null,
    ].filter(Boolean))
  }
  if (chat.hitlStatus === 'idle') return null
  return el('section', {
    class: 'practice-hitl practice-hitl--resolved',
    role: 'status',
    'aria-live': 'polite',
    dataset: { hitlState: chat.hitlStatus },
  }, [
    el('h3', { class: 'practice-hitl__title', text: `人工确认：${hitlStatusLabel(chat.hitlStatus)}` }),
    el('p', { class: 'practice-hitl__message', text: hitlResolutionMessage({ action: chat.hitlAction }) }),
  ])
}

function buildChat() {
  const chat = state.chat
  const availability = qaAvailability(endpoint(), modelKey())
  const unavailable = !state.selected || !availability.available
  const running = chat.status === 'running'
  const query = el('textarea', {
    class: 'practice-chat__input',
    maxlength: 2000,
    placeholder: '针对当前题目提问，例如：为什么要用条件概率？',
    disabled: unavailable || running,
  })
  query.value = chat.query
  query.addEventListener('input', () => { chat.query = query.value })

  const actions = [
    el('button', {
      class: 'button button--primary',
      type: 'submit',
      text: running ? '答疑进行中…' : '开始答疑',
      disabled: unavailable || running,
    }),
  ]
  if (running && !chat.pendingHitl) {
    actions.push(el('button', {
      class: 'button',
      type: 'button',
      text: '停止答疑',
      onclick: stopChat,
    }))
  }
  const form = el('form', { class: 'practice-chat__form' }, [
    query,
    el('div', { class: 'practice-actions' }, actions),
  ])
  form.addEventListener('submit', (event) => {
    event.preventDefault()
    startChat()
  })

  const settingsAction = !availability.available
    ? el('a', { class: 'button', href: '#/settings?tab=model', text: '去设置模型' })
    : null
  const notices = compact([
    !state.selected ? notice({ message: '请先选择一道题，再把题目作为上下文提问。', tone: 'info' }) : null,
    state.selected && !availability.available ? notice({ message: availability.message, tone: 'warn' }) : null,
    chat.error ? notice({ message: chat.error, tone: 'danger' }) : null,
    settingsAction,
  ])
  let statusText = '尚未开始'
  if (chat.pendingHitl) statusText = '等待人工确认…'
  else if (running) statusText = '答疑进行中…'
  else if (chat.status === 'done') statusText = '答疑完成'
  else if (chat.status === 'error') statusText = '答疑失败'
  if (!availability.available) statusText = '答疑暂不可用；非答疑功能仍可使用'
  return el('div', {
    class: 'practice-chat',
    dataset: {
      chatAvailability: availability.available ? 'available' : 'unavailable',
      chatUnavailableCode: availability.code,
    },
  }, [
    ...notices,
    form,
    el('p', { class: 'practice-chat__status', text: statusText }),
    buildHitlPanel(),
    chat.frames.length || running
      ? renderAnswerResult(chat, { renderFrame: renderChatFrame, processTitle: '答疑过程', showError: false })
      : emptyState({ title: '暂无答疑事件', hint: '提交问题后，事件会按服务端返回顺序逐步显示。' }),
  ].filter(Boolean))
}

function buildPracticeContent(current) {
  const notices = compact([
    current.error ? notice({ message: current.error, tone: 'danger' }) : null,
    current.backendUnavailable ? notice({ message: current.notice, tone: 'info' }) : null,
  ])
  return el('div', { class: 'practice-content', dataset: { block: 'practice-content' } }, [
    ...notices,
    el('div', { class: 'practice-layout' }, [
      card({ title: '题目列表', body: buildProblemList() }),
      el('div', { class: 'practice-workspace' }, [
        card({ title: '当前题目', body: buildProblem() }),
        card({ title: '作答', body: buildAnswer() }),
        card({ title: '提示', body: buildHints() }),
        card({ title: '判定结果', body: buildResult() }),
        card({ title: '答疑与人工确认', body: buildChat() }),
      ]),
    ]),
  ])
}

function buildLoading() {
  return el('div', { class: 'practice-content' }, [
    card({ title: '题目列表', body: skeleton({ lines: 4 }) }),
  ])
}

async function submitAnswer() {
  if (!state?.selected || state.backendUnavailable || state.loading) return
  const answer = state.answer.trim()
  if (!answer) {
    state.error = '请先输入答案。'
    draw()
    return
  }
  state.loading = true
  state.error = ''
  draw()
  try {
    state.result = await post('/api/practice/grade', {
      item_id: problemId(state.selected),
      answer,
      duration_ms: Math.max(0, Date.now() - state.startedAt),
      session_id: sessionId(),
    })
  } catch (error) {
    state.error = operationMessage(error, '判定')
  } finally {
    state.loading = false
    draw()
  }
}

async function requestHint() {
  if (!state?.selected || state.backendUnavailable || state.loading) return
  state.loading = true
  state.error = ''
  draw()
  try {
    const hint = await post('/api/practice/hint', {
      item_id: problemId(state.selected),
      session_id: sessionId(),
    })
    state.hints.push(hint)
  } catch (error) {
    state.error = operationMessage(error, '提示')
  } finally {
    state.loading = false
    draw()
  }
}

async function fetchProblems(route) {
  const query = new URLSearchParams({ limit: '30' })
  if (route.query.kc) query.set('kc', route.query.kc)
  const page = await get(`/api/problems?${query.toString()}`)
  return Array.isArray(page?.items) ? page.items : []
}

function chooseProblem(problems, itemId) {
  return problems.find((item) => problemId(item) === itemId) || problems[0] || null
}

export async function renderPractice(route = { query: {} }) {
  const main = qs('#app-main')
  if (!main) return
  const view = route.query.view === 'wrong' ? 'wrong' : 'practice'
  const kc = String(route.query.kc || '')
  const seq = ++renderSeq
  if (activeChatAbort) { activeChatAbort.abort(); activeChatAbort = null }
  const knowledge = await loadKnowledgeNodes().catch(() => [])
  if (seq !== renderSeq) return
  const contentHost = el('div', { class: 'practice-content-host', dataset: { practiceContent: '' } })
  mount(main, buildPracticeShell(view, kc, knowledge, contentHost))
  if (view === 'wrong') {
    await renderWrongReview(route, contentHost, knowledge)
    return
  }
  mainEl = contentHost
  mount(contentHost, buildLoading())

  let problems = FALLBACK_PROBLEMS
  let backendUnavailable = false
  let noticeText = '题库接口尚未就绪（属 W2 · 后端与数据）；当前显示契约示例，接口接通后自动加载真实题目。'
  try {
    const realProblems = await fetchProblems(route)
    problems = realProblems
    noticeText = realProblems.length ? '' : '题库暂无题目，请等待内容资产加载。'
  } catch (error) {
    backendUnavailable = true
    noticeText = fallbackMessage(error)
  }
  if (seq !== renderSeq) return
  if (activeChatAbort) { activeChatAbort.abort(); activeChatAbort = null }
  state = {
    kc: route.query.kc || '',
    view: 'practice',
    knowledge,
    problems,
    selected: chooseProblem(problems, route.query.item),
    answer: '',
    hints: [],
    result: null,
    chat: {
      query: '',
      frames: [],
      status: 'idle',
      error: '',
      errorCode: '',
      runId: '',
      body: '',
      steps: [],
      finalAnswer: '',
      citations: [],
      verification: null,
      pendingHitl: null,
      hitlStatus: 'idle',
      hitlAction: '',
      hitlDraft: '',
      hitlSubmitting: false,
    },
    loading: false,
    error: '',
    backendUnavailable,
    notice: noticeText,
    startedAt: Date.now(),
  }
  draw()
}

register('#/practice', renderPractice)
