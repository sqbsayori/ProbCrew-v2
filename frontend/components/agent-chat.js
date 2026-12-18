/** 学习助手对话展示组件：头像、消息气泡和可折叠过程轨迹。 */
import { el } from '../core/dom.js'

function avatar(role) {
  return el('span', {
    class: `agent-message__avatar agent-message__avatar--${role}`,
    'aria-hidden': 'true',
    text: role === 'user' ? '你' : 'P',
  })
}

export function agentMessage({ role = 'assistant', meta = '', children = [], streaming = false } = {}) {
  const body = el('div', { class: 'agent-message__body' }, children.filter(Boolean))
  if (streaming) body.dataset.streaming = 'true'
  return el('article', { class: `agent-message agent-message--${role}` }, [
    avatar(role),
    el('div', { class: 'agent-message__main' }, [
      meta ? el('div', { class: 'agent-message__meta', text: meta }) : null,
      body,
    ].filter(Boolean)),
  ])
}

const TOOL_LABELS = Object.freeze({
  search_course_evidence: '检索课程证据',
  get_course_map: '读取课程地图',
  get_course_context: '读取知识点上下文',
  get_learning_snapshot: '读取学情快照',
  query_case_catalog: '查询案例目录',
  get_case: '读取案例',
  query_visualization_catalog: '查询可视化资源',
  llm: '调用模型',
  retrieval: '检索课程证据',
  sympy_recompute: 'SymPy 符号重算',
  symbolic_equivalence: '符号等价校验',
})

const REASONING_TICKER_LINE_CHARS = 48

function traceName(tool) {
  const raw = String(tool || '工具')
  const label = TOOL_LABELS[raw]
  return label ? `${label}（${raw}）` : raw
}

export function traceLabel(item) {
  const durationValue = item?.duration_ms
  const countValue = item?.result_count
  const duration = durationValue !== null && durationValue !== undefined && Number.isFinite(Number(durationValue))
    ? ` · ${Math.round(Number(durationValue))}ms`
    : ''
  const count = countValue !== null && countValue !== undefined && Number.isFinite(Number(countValue))
    ? ` · ${countValue} 条`
    : ''
  const reason = item?.status !== 'running' && item?.status !== 'ok' && item?.reason ? ` · ${item.reason}` : ''
  return `${traceName(item?.tool)}${count}${duration}${reason}`
}

/** 把连续思考文本切成固定长度的滚动预览行，只保留末尾两行。 */
export function reasoningPreviewLines(value, limit = 2) {
  const normalized = String(value || '').replace(/\r\n?/g, '\n').replace(/[ \t]+/g, ' ').trim()
  if (!normalized) return []
  const segments = normalized.split(/\n+/).flatMap((line) => (
    line.match(/[^。！？；.!?;]+[。！？；.!?;]*/g) || [line]
  ))
  const lines = []
  for (const segment of segments) {
    const text = segment.trim()
    if (!text) continue
    for (let index = 0; index < text.length; index += REASONING_TICKER_LINE_CHARS) {
      lines.push(text.slice(index, index + REASONING_TICKER_LINE_CHARS))
    }
  }
  return lines.slice(-Math.max(1, Number(limit) || 2))
}

function tickerNode({ lines = [], hidden = false } = {}) {
  const ticker = el('div', {
    class: 'agent-tool-trace__ticker',
    dataset: { reasoningTicker: '', lines: JSON.stringify(lines) },
    hidden,
  }, [
    el('div', { class: 'agent-tool-trace__ticker-track', dataset: { reasoningTrack: '' } },
      lines.map((line) => el('span', { class: 'agent-tool-trace__ticker-line', text: line }))),
  ])
  ticker.dataset.lines = JSON.stringify(lines)
  return ticker
}

function processSummary({ thinking, running, toolCount, hasReasoning, reasoningStatus }) {
  let status = ' · 已完成'
  let meta = ''
  if (thinking) {
    status = ' · 正在思考…'
    meta = toolCount ? `${toolCount} 个工具已完成` : ''
  } else if (running) {
    status = toolCount ? ' · 正在执行工具…' : ' · 正在处理…'
    meta = toolCount ? `${toolCount} 个工具` : ''
  } else {
    const parts = []
    if (toolCount) parts.push(`${toolCount} 个工具`)
    if (hasReasoning) parts.push(reasoningStatus === 'failed' ? '思考未完成' : '思考')
    meta = parts.join(' + ')
  }
  return { status, meta }
}

export function agentToolTrace({
  trace = [],
  plan = null,
  running = false,
  reasoning = null,
  open = null,
  reasoningOpen = null,
  showReasoning = true,
  onToggle = null,
  onReasoningToggle = null,
  renderReasoning = null,
} = {}) {
  const items = Array.isArray(trace) ? trace : []
  const reasoningStatus = ['thinking', 'done', 'failed'].includes(reasoning?.status) ? reasoning.status : 'idle'
  const hasReasoning = reasoningStatus !== 'idle'
  if (!items.length && (!hasReasoning || !showReasoning)) return null

  const thinking = reasoningStatus === 'thinking'
  const isOpen = open === null || open === undefined ? Boolean(running) : Boolean(open)
  const isReasoningOpen = reasoningOpen === null || reasoningOpen === undefined
    ? thinking
    : Boolean(reasoningOpen)
  const task = String(plan?.summary || '').trim()
  const toolCount = items.length
  const reasoningText = String(reasoning?.text || '')
  const summary = processSummary({ thinking, running, toolCount, hasReasoning, reasoningStatus })

  const bodyChildren = []
  if (task) bodyChildren.push(el('p', { class: 'agent-tool-trace__plan', text: task }))

  const steps = items.map((item) => el('li', {
    class: 'agent-tool-trace__item',
    dataset: { status: item.status || 'failed' },
  }, [
    el('span', { class: 'agent-tool-trace__dot', 'aria-hidden': 'true' }),
    el('span', { class: 'agent-tool-trace__label', text: traceLabel(item) }),
  ]))

  if (hasReasoning) {
    const thinkingState = thinking ? '正在思考' : reasoningStatus === 'failed' ? '思考未完成' : '思考已完成'
    const hasReasoningBody = showReasoning && (thinking || Boolean(reasoningText))
    const thinkingSummaryChildren = [
      el('span', { class: 'agent-tool-trace__thinking-state', text: thinkingState }),
      hasReasoningBody
        ? el('span', { class: 'agent-tool-trace__thinking-chevron', 'aria-hidden': 'true', text: '›' })
        : null,
    ].filter(Boolean)

    let thinkingRow = null
    if (hasReasoningBody) {
      const reasoningBodyChildren = []
      if (thinking) {
        const lines = reasoningPreviewLines(reasoningText)
        reasoningBodyChildren.push(tickerNode({ lines, hidden: lines.length === 0 }))
      } else {
        const content = renderReasoning
          ? renderReasoning(reasoningText)
          : el('div', { class: 'agent-tool-trace__reasoning-plain', text: reasoningText })
        reasoningBodyChildren.push(el('div', { class: 'agent-tool-trace__reasoning' }, [
          content,
          reasoning?.truncated ? el('p', { class: 'agent-tool-trace__reasoning-note', text: '后续思考内容已省略。' }) : null,
          el('p', { class: 'agent-tool-trace__reasoning-note', text: '模型生成，仅供参考。' }),
        ].filter(Boolean)))
      }
      thinkingRow = el('details', {
        class: 'agent-tool-trace__thinking-details',
        open: isReasoningOpen,
      }, [
        el('summary', {}, thinkingSummaryChildren),
        el('div', { class: 'agent-tool-trace__thinking-body' }, reasoningBodyChildren),
      ])
      thinkingRow.addEventListener('toggle', () => {
        if (typeof onReasoningToggle === 'function') onReasoningToggle(Boolean(thinkingRow.open))
      })
    } else {
      thinkingRow = el('div', { class: 'agent-tool-trace__thinking-summary' }, thinkingSummaryChildren)
    }

    steps.push(el('li', {
      class: 'agent-tool-trace__item agent-tool-trace__item--thinking',
      dataset: { status: thinking ? 'thinking' : reasoningStatus === 'failed' ? 'failed' : 'ok' },
    }, [
      el('span', { class: 'agent-tool-trace__dot', 'aria-hidden': 'true' }),
      el('div', { class: 'agent-tool-trace__thinking' }, [thinkingRow]),
    ]))
  }

  if (steps.length) bodyChildren.push(el('ol', { class: 'agent-tool-trace__list' }, steps))

  const details = el('details', { class: 'agent-tool-trace', open: isOpen }, [
    el('summary', {}, [
      el('span', { class: 'agent-tool-trace__chevron', 'aria-hidden': 'true', text: '›' }),
      el('span', { class: 'agent-tool-trace__summary-title', text: '过程' }),
      el('span', { class: 'agent-tool-trace__summary-status', text: summary.status }),
      summary.meta ? el('span', { class: 'agent-tool-trace__summary-meta', text: summary.meta }) : null,
    ].filter(Boolean)),
    el('div', { class: 'agent-tool-trace__body' }, bodyChildren),
  ])
  details.addEventListener('toggle', () => {
    if (typeof onToggle === 'function') onToggle(Boolean(details.open))
  })
  return details
}
