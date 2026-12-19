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

const PLAN_REASON_LABELS = Object.freeze({
  observation_insufficient: '上一轮工具结果不足',
  deterministic_retry: '上一轮结果不足，补充下一步查询',
  deterministic_stop: '现有结果已足够，停止继续调用工具',
  deterministic_rule: '按规则完成规划',
  deterministic_social_or_boundary: '无需工具，直接回答',
  ambiguous_request: '问题存在歧义，需要确认',
  trivial_social: '简单交流，无需工具',
  empty_observation: '工具没有返回可用结果',
  no_matching_results: '工具没有返回匹配结果',
  tool_failed: '工具调用失败，需要调整',
})

export function planReasonLabel(reason) {
  const raw = String(reason || '').trim()
  if (!raw) return '上一轮工具结果不足'
  if (PLAN_REASON_LABELS[raw]) return PLAN_REASON_LABELS[raw]
  const lower = raw.toLowerCase()
  if (/(empty|not_found|no_hit|no_match|missing)/.test(lower)) return '工具没有返回匹配结果'
  if (/(fail|error|timeout)/.test(lower)) return '工具调用未完成'
  if (/(stop|done|enough|satisfied)/.test(lower)) return '当前结果已足够'
  if (/(retry|insufficient|need|more|again)/.test(lower)) return '当前结果不足，需要继续查询'
  return raw.replace(/[_-]+/g, ' ').slice(0, 80)
}

function normalizeProcessPlans(plans, legacyPlan) {
  const source = Array.isArray(plans) && plans.length ? plans : (legacyPlan ? [legacyPlan] : [])
  return source.filter((item) => item && typeof item === 'object').map((item, index) => {
    const round = Number(item.round)
    return { ...item, round: Number.isInteger(round) && round > 0 ? round : index + 1 }
  }).slice(0, 4)
}

function itemRound(item) {
  const round = Number(item?.round)
  return Number.isInteger(round) && round > 0 ? round : 1
}

function toolGroupStatus(items) {
  const states = (Array.isArray(items) ? items : []).map((item) => item?.status)
  if (states.some((status) => status === 'running')) return 'running'
  if (states.some((status) => status === 'failed' || status === 'rejected')) return 'failed'
  return 'ok'
}

function planStepLabels(plan) {
  return (Array.isArray(plan?.steps) ? plan.steps : [])
    .map((step) => String(step?.label || step?.node || '').trim())
    .filter(Boolean)
}

function planAdjustment(current, previous) {
  const currentNodes = (Array.isArray(current?.steps) ? current.steps : []).map((step) => String(step?.node || ''))
  if (currentNodes.includes('clarify')) return '停止工具调用，改为确认问题'
  if (currentNodes.includes('finalize')) return '停止工具调用，直接组织回答'
  const currentLabels = planStepLabels(current)
  const previousLabels = planStepLabels(previous)
  if (currentLabels.length && currentLabels.join('|') !== previousLabels.join('|')) {
    return `调整为：${currentLabels.join('、')}`
  }
  const summary = String(current?.summary || '').trim()
  if (summary && summary !== String(previous?.summary || '').trim()) return `调整为：${summary}`
  return `按调整后的计划继续：${summary || currentLabels.join('、') || '直接组织回答'}`
}

export function buildProcessStages({
  plans = [],
  plan = null,
  trace = [],
  reasoning = null,
  running = false,
  streaming = false,
  failed = false,
} = {}) {
  const planItems = normalizeProcessPlans(plans, plan)
  const items = Array.isArray(trace) ? trace : []
  const reasoningStatus = ['thinking', 'done', 'failed'].includes(reasoning?.status) ? reasoning.status : 'idle'
  const hasReasoning = reasoningStatus !== 'idle'
  const grouped = new Map()
  for (const item of items) {
    const round = itemRound(item)
    grouped.set(round, [...(grouped.get(round) || []), item])
  }
  const usedRounds = new Set()
  const takeRound = (round) => {
    usedRounds.add(round)
    return grouped.get(round) || []
  }

  const stages = []
  const addToolStage = (kind, label, roundItems) => {
    if (!roundItems.length) return
    stages.push({
      kind,
      label,
      status: toolGroupStatus(roundItems),
      meta: `${roundItems.length} 个工具`,
      items: roundItems,
    })
  }

  if (planItems.length) {
    const first = planItems[0]
    stages.push({
      kind: 'planning',
      label: '规划',
      status: 'ok',
      meta: '已完成',
      detail: String(first.summary || '').trim(),
    })
    addToolStage('tools', '工具调用', takeRound(first.round))
    for (let index = 1; index < planItems.length; index += 1) {
      const current = planItems[index]
      const previous = planItems[index - 1]
      stages.push({
        kind: 'replan',
        label: '重规划',
        status: 'ok',
        meta: '已调整',
        detail: `原因：${planReasonLabel(current.reason)}`,
        adjustment: `调整：${planAdjustment(current, previous)}`,
      })
      addToolStage('followup_tools', '后续工具', takeRound(current.round))
    }
    const unassigned = items.filter((item) => !usedRounds.has(itemRound(item)))
    addToolStage(planItems.length > 1 ? 'followup_tools' : 'tools', planItems.length > 1 ? '后续工具' : '工具调用', unassigned)
  } else {
    addToolStage('tools', '工具调用', items)
  }

  if (stages.length || hasReasoning) {
    const thinking = reasoningStatus === 'thinking'
    stages.push({
      kind: 'answer',
      label: '最终回答',
      status: failed ? 'failed' : running ? 'running' : 'ok',
      meta: failed ? '未完成' : (streaming || thinking) ? '正在生成' : running ? '进行中' : '已完成',
    })
  }
  return stages
}

function processSummary({
  thinking,
  streaming,
  running,
  toolCount,
  hasReasoning,
  reasoningStatus,
  replanCount,
}) {
  let status = ' · 已完成'
  let meta = ''
  const completedParts = []
  if (replanCount) completedParts.push(`重规划 ${replanCount} 次`)
  if (toolCount) completedParts.push(`${toolCount} 个工具`)
  if (hasReasoning) completedParts.push(reasoningStatus === 'failed' ? '思考未完成' : '思考')

  if (thinking) {
    status = ' · 正在思考…'
    meta = toolCount ? `${toolCount} 个工具已完成` : ''
  } else if (streaming) {
    status = ' · 正在生成回答…'
    meta = completedParts.join(' · ')
  } else if (running) {
    status = toolCount ? ' · 正在执行工具…' : ' · 正在处理…'
    meta = toolCount ? `${toolCount} 个工具` : ''
  } else {
    meta = completedParts.join(' · ')
  }
  return { status, meta }
}

export function agentToolTrace({
  trace = [],
  plan = null,
  plans = [],
  running = false,
  streaming = false,
  failed = false,
  reasoning = null,
  open = null,
  reasoningOpen = null,
  showReasoning = true,
  onToggle = null,
  onReasoningToggle = null,
  renderReasoning = null,
} = {}) {
  const items = Array.isArray(trace) ? trace : []
  const planItems = normalizeProcessPlans(plans, plan)
  const reasoningStatus = ['thinking', 'done', 'failed'].includes(reasoning?.status) ? reasoning.status : 'idle'
  const hasReasoning = reasoningStatus !== 'idle'
  if (!planItems.length && !items.length && !hasReasoning) return null

  const thinking = reasoningStatus === 'thinking'
  const isOpen = open === null || open === undefined ? Boolean(running) : Boolean(open)
  const isReasoningOpen = reasoningOpen === null || reasoningOpen === undefined
    ? thinking
    : Boolean(reasoningOpen)
  const toolCount = items.length
  const replanCount = Math.max(0, planItems.length - 1)
  const reasoningText = String(reasoning?.text || '')
  const summary = processSummary({
    thinking, streaming, running, toolCount, hasReasoning, reasoningStatus, replanCount,
  })
  const stages = buildProcessStages({
    plans: planItems, trace: items, reasoning, running, streaming, failed,
  })

  const renderToolList = (roundItems) => el('ol', { class: 'agent-tool-trace__sublist' }, roundItems.map((item) => el('li', {
    class: 'agent-tool-trace__item',
    dataset: { status: item.status || 'failed' },
  }, [
    el('span', { class: 'agent-tool-trace__dot', 'aria-hidden': 'true' }),
    el('span', { class: 'agent-tool-trace__label', text: traceLabel(item) }),
  ])))

  let reasoningItem = null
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

    reasoningItem = el('li', {
      class: 'agent-tool-trace__item agent-tool-trace__item--thinking',
      dataset: { status: thinking ? 'thinking' : reasoningStatus === 'failed' ? 'failed' : 'ok' },
    }, [
      el('span', { class: 'agent-tool-trace__dot', 'aria-hidden': 'true' }),
      el('div', { class: 'agent-tool-trace__thinking' }, [thinkingRow]),
    ])
  }

  const stageNodes = stages.map((stage) => {
    const children = []
    if (stage.detail) children.push(el('p', { class: 'agent-tool-trace__stage-detail', text: stage.detail }))
    if (stage.adjustment) children.push(el('p', { class: 'agent-tool-trace__stage-adjustment', text: stage.adjustment }))
    if (stage.items?.length) children.push(renderToolList(stage.items))
    if (stage.kind === 'answer' && reasoningItem) {
      children.push(el('ol', { class: 'agent-tool-trace__sublist' }, [reasoningItem]))
    }
    return el('li', {
      class: 'agent-tool-trace__stage',
      dataset: { kind: stage.kind, status: stage.status },
    }, [
      el('span', { class: 'agent-tool-trace__dot', 'aria-hidden': 'true' }),
      el('div', { class: 'agent-tool-trace__stage-content' }, [
        el('div', { class: 'agent-tool-trace__stage-head' }, [
          el('span', { class: 'agent-tool-trace__label', text: stage.label }),
          stage.meta ? el('span', { class: 'agent-tool-trace__stage-meta', text: stage.meta }) : null,
        ].filter(Boolean)),
        ...children,
      ]),
    ])
  })

  const details = el('details', { class: 'agent-tool-trace', open: isOpen }, [
    el('summary', {}, [
      el('span', { class: 'agent-tool-trace__chevron', 'aria-hidden': 'true', text: '›' }),
      el('span', { class: 'agent-tool-trace__summary-title', text: '过程' }),
      el('span', { class: 'agent-tool-trace__summary-status', text: summary.status }),
      summary.meta ? el('span', { class: 'agent-tool-trace__summary-meta', text: summary.meta }) : null,
    ].filter(Boolean)),
    el('div', { class: 'agent-tool-trace__body' }, [
      el('ol', { class: 'agent-tool-trace__stages' }, stageNodes),
    ]),
  ])
  details.addEventListener('toggle', () => {
    if (typeof onToggle === 'function') onToggle(Boolean(details.open))
  })
  return details
}
