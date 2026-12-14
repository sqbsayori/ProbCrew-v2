/**
 * `frontend/components/index.js` —— 复用 UI 的**公开入口**（`docs/03 §5.1`）。
 *
 * 归属：`frontend/components/**` 是**架构与集成**的（`docs/05 §3`）；
 * `features/*` 只能用、不能改（域四的"不做什么"）。
 * 依赖方向：`components` 只能依赖 `core`，**不得 import `features/`**（`docs/03 §3.1`）。
 *
 * ★ 本轮（W0a）交出的是**最小可用集**：卡片 / 表格 / 空态 / 骨架态 / 提示条 + 图表占位。
 * 全部用 `core/dom.js` 组装（**没有一处 `innerHTML`** —— R-E）。
 * ★ 视觉一律走 `styles/components.css` 的类名，色值只来自 `tokens.css`（R-D）。
 *
 * 用法示例（域四照 `contracts/*.schema.json` 的 `examples` 当假数据即可）：
 * ```js
 * import { card, table, emptyState, skeleton, notice } from '../components/index.js'
 *
 * main.append(card({
 *   title: '错题本',
 *   body: table({
 *     columns: [{ key: 'stem', label: '题目' }, { key: 'kc', label: '知识点' }],
 *     rows: [{ stem: '贝叶斯公式…', kc: 'kc_bayes' }],
 *     empty: '还没有错题',
 *   }),
 * }))
 * ```
 */

import { el, text } from '../core/dom.js'

export {
  absorbAnswerFrame,
  createAnswerState,
  recordAnswerFrame,
  renderAnswerFrame,
  renderAnswerResult,
} from './answer-stream.js'
export { evidenceCard, renderMixedMath } from './evidence.js'
export { assistantArtifactCard, assistantArtifactList } from './assistant-artifact.js'
export { agentMessage, agentToolTrace } from './agent-chat.js'
export { visualizationChart, visualizationReadoutSummary } from './visualization.js'

/** 组件清单（供文档与"这一版有什么"的检索用）。 */
export const COMPONENTS = Object.freeze([
  'card',
  'table',
  'emptyState',
  'skeleton',
  'notice',
  'statusBadge',
  'resourceCard',
  'formField',
  'searchBar',
  'parameterControl',
  'choiceGroup',
  'feedbackPanel',
  'formulaSurface',
  'stepProgress',
  'miniBarChart',
  'probabilityTree',
  'chart',
  'evidenceCard',
  'assistantArtifactCard',
  'assistantArtifactList',
  'agentMessage',
  'agentToolTrace',
  'visualizationChart',
])

/**
 * 卡片。
 * @param {{ title?: string, badges?: Node[], description?: string, actions?: Node[], body?: Node|string|Array<Node|string>, footer?: Node|string }} [options]
 * @returns {HTMLElement}
 */
export function card({ title, badges = [], description = '', actions = [], body = null, footer = null } = {}) {
  const node = el('section', { class: 'card' })
  if (title !== undefined || badges.length > 0) {
    const head = el('header', { class: 'card__head' })
    if (title !== undefined) head.append(el('h2', { class: 'card__title', text: title }))
    if (badges.length > 0) head.append(el('div', { class: 'card__badges' }, badges))
    node.append(head)
  }
  if (description) node.append(el('p', { class: 'card__description', text: description }))
  if (body !== null) node.append(el('div', { class: 'card__body' }, asNodes(body)))
  if (actions.length > 0) node.append(el('div', { class: 'card__actions' }, actions))
  if (footer !== null) node.append(el('footer', { class: 'card__foot' }, asNodes(footer)))
  return node
}

/**
 * 表格。`rows` 为空时渲染 `empty` 空态（而不是一张没有行的空表）。
 *
 * @param {{
 *   columns: { key: string, label: string, render?: (row: any) => Node|string }[],
 *   rows?: any[],
 *   empty?: string,
 *   caption?: string,
 * }} options
 * @returns {HTMLElement}
 */
export function table({ columns = [], rows = [], empty = '暂无数据', caption } = {}) {
  if (rows.length === 0) return emptyState({ title: empty })
  const headCells = columns.map((column) => el('th', { scope: 'col', text: column.label }))
  const bodyRows = rows.map((row) => el('tr', {}, columns.map((column) => {
    const value = column.render ? column.render(row) : row[column.key]
    return el('td', {}, value instanceof Node ? [value] : [text(value)])
  })))
  const node = el('table', { class: 'table' }, [
    ...(caption ? [el('caption', { class: 'page__subtitle', text: caption })] : []),
    el('thead', {}, [el('tr', {}, headCells)]),
    el('tbody', {}, bodyRows),
  ])
  return el('div', { class: 'table-wrap', role: 'region', 'aria-label': '可横向滚动的数据表', tabindex: '0' }, [node])
}

/**
 * 空态。
 * @param {{ title?: string, hint?: string }} [options]
 * @returns {HTMLElement}
 */
export function emptyState({ title = '暂无内容', hint = '' } = {}) {
  return el('div', { class: 'empty' }, [
    el('p', { class: 'empty__title', text: title }),
    ...(hint ? [el('p', { class: 'empty__hint', text: hint })] : []),
  ])
}

/**
 * 骨架态（加载中）。
 * @param {{ lines?: number }} [options]
 * @returns {HTMLElement}
 */
export function skeleton({ lines = 3 } = {}) {
  const rows = []
  for (let index = 0; index < lines; index += 1) {
    rows.push(el('div', {
      class: index === lines - 1 ? 'skeleton__line skeleton__line--short' : 'skeleton__line',
    }))
  }
  return el('div', { class: 'skeleton', role: 'status', 'aria-busy': 'true' }, rows)
}

/**
 * 提示条 —— 也用于 F17/F18 一类**显式降级话术**（`docs/06 §4` 出口条件 2：不得静默）。
 * @param {{ message: string, tone?: 'info'|'success'|'warn'|'danger' }} options
 * @returns {HTMLElement}
 */
export function notice({ message, tone = 'info' }) {
  return el('div', { class: `notice notice--${tone}`, role: tone === 'danger' ? 'alert' : 'status' }, [
    el('p', { class: 'notice__message', text: message }),
  ])
}

/** 状态胶囊：用于卡片右上角等短状态，不承载长句。 */
export function statusBadge({ label, tone = 'info' } = {}) {
  return el('span', { class: `ui-badge ${tone === 'info' ? '' : `ui-badge--${tone}`}`.trim(), text: label })
}

/**
 * 统一资源卡：案例、可视化等资源共用标题、知识点、灰色简述与左下操作区。
 * @param {{ title: string, knowledge?: Array<Node|string>, description?: string, actions?: Array<Node>, dataset?: Record<string,string> }} options
 */
export function resourceCard({ title, knowledge = [], description = '', actions = [], dataset = {} } = {}) {
  const node = el('article', { class: 'ui-resource-card', dataset }, [
    el('header', { class: 'ui-resource-card__head' }, [
      el('div', { class: 'ui-resource-card__heading' }, [
        el('h3', { class: 'ui-resource-card__title', text: title }),
      ]),
      knowledge.length
        ? el('div', { class: 'ui-resource-card__knowledge' }, knowledge.map((item) => (
          item instanceof Node ? item : statusBadge({ label: String(item), tone: 'info' })
        )))
        : null,
    ].filter(Boolean)),
    description ? el('p', { class: 'ui-resource-card__description', text: description }) : null,
    actions.length ? el('footer', { class: 'ui-resource-card__foot' }, actions) : null,
  ].filter(Boolean))
  return node
}

/** 统一字段：标签、控件与辅助说明使用同一垂直节奏。 */
export function formField({ label, control, hint = '' } = {}) {
  return el('label', { class: 'ui-field' }, [
    el('span', { class: 'ui-field__label', text: label }),
    control,
    hint ? el('span', { class: 'ui-field__hint', text: hint }) : null,
  ].filter(Boolean))
}

/** 统一检索栏：输入框与主操作按钮使用同一栅格和移动端换行规则。 */
export function searchBar({ input, action, onSubmit, className = '' } = {}) {
  const button = action || el('button', { class: 'button button--primary', type: 'submit', text: '检索' })
  button.setAttribute('type', 'submit')
  const form = el('form', { class: `ui-search-bar ${className}`.trim(), role: 'search' }, [input, button])
  form.addEventListener('submit', (event) => {
    event.preventDefault()
    onSubmit?.(String(input.value || '').trim(), event)
  })
  return form
}

/** 统一参数滑块：当前值随输入实时更新。 */
export function parameterControl({ label, value, min = 0, max = 100, step = 1, hint = '', format = (item) => String(item), onInput } = {}) {
  const output = el('output', { class: 'ui-parameter__value', text: format(value) })
  const input = el('input', {
    class: 'ui-range', type: 'range', min, max, step, value,
    'aria-label': `${label} ${format(value)}`,
  })
  input.addEventListener('input', () => {
    const next = Number(input.value)
    output.textContent = format(next)
    input.setAttribute('aria-label', `${label} ${output.textContent}`)
    onInput?.(next)
  })
  return el('div', { class: 'ui-parameter' }, [
    el('div', { class: 'ui-parameter__head' }, [
      el('span', { class: 'ui-field__label', text: label }),
      output,
    ]),
    input,
    hint ? el('span', { class: 'ui-field__hint', text: hint }) : null,
  ].filter(Boolean))
}

/** 统一单选组：使用 radio 语义，并支持方向键、Home、End。 */
export function choiceGroup({ label, options = [], value = null, states = {}, disabled = false, onChange } = {}) {
  const group = el('div', { class: 'ui-choice-group', role: 'radiogroup', 'aria-label': label })
  const selectedIndex = Math.max(0, options.findIndex((option) => option.id === value))
  const buttons = options.map((option, index) => {
    const state = states[option.id] || ''
    const selected = option.id === value
    const button = el('button', {
      class: `ui-choice ${state ? `is-${state}` : ''}`.trim(),
      type: 'button', role: 'radio', 'aria-checked': String(selected),
      tabindex: selected || (!value && index === 0) ? '0' : '-1',
      disabled: disabled || Boolean(option.disabled),
    }, [
      el('span', { class: 'ui-choice__mark', 'aria-hidden': 'true' }),
      el('span', {}, [
        el('strong', { text: option.label }),
        option.detail ? el('small', { text: option.detail }) : null,
      ].filter(Boolean)),
    ])
    button.addEventListener('click', () => onChange?.(option.id))
    button.addEventListener('keydown', (event) => {
      let nextIndex = null
      if (event.key === 'ArrowRight' || event.key === 'ArrowDown') nextIndex = (index + 1) % options.length
      else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') nextIndex = (index - 1 + options.length) % options.length
      else if (event.key === 'Home') nextIndex = 0
      else if (event.key === 'End') nextIndex = options.length - 1
      if (nextIndex === null) return
      event.preventDefault()
      buttons[nextIndex]?.focus()
      buttons[nextIndex]?.click()
    })
    return button
  })
  group.append(...buttons)
  group.dataset.selectedIndex = String(selectedIndex)
  return group
}

/** 统一反馈面板：不使用图标，仅通过标题、正文和语义边框表达状态。 */
export function feedbackPanel({ title, message = '', tone = 'info', role } = {}) {
  return el('div', {
    class: `ui-feedback ui-feedback--${tone}`,
    role: role || (tone === 'danger' ? 'alert' : 'status'),
  }, [
    el('div', {}, [
      el('strong', { text: title }),
      ...(message ? [el('div', { class: 'ui-feedback__message' }, asNodes(message))] : []),
    ]),
  ])
}

/** 统一公式表面：标题为加粗文本，正文负责横向滚动。 */
export function formulaSurface({ title, content, note = '', actions = [], hidden = false } = {}) {
  return el('section', { class: 'ui-formula', hidden: hidden || null }, [
    el('div', { class: 'ui-formula__head' }, [
      el('strong', { class: 'ui-formula__title', text: title }),
      ...actions,
    ]),
    el('div', { class: 'ui-formula__content' }, asNodes(content)),
    note ? el('p', { class: 'ui-formula__note', text: note }) : null,
  ].filter(Boolean))
}

/** 统一步骤进度：步骤锁定、已访问和当前步骤共用同一结构。 */
export function stepProgress({ label = '步骤', steps = [], currentIndex = 0, visitedIds = [], canJump = () => true, onSelect } = {}) {
  return el('ol', { class: 'ui-step-progress', 'aria-label': label }, steps.map((step, index) => {
    const id = step.id ?? step.step_id
    const active = index === currentIndex
    const complete = visitedIds.includes(id)
    const disabled = !canJump(index)
    return el('li', {}, [
      el('button', {
        class: `ui-step ${active ? 'is-active' : ''} ${complete ? 'is-complete' : ''}`.trim(),
        type: 'button', disabled, 'aria-current': active ? 'step' : null,
        onclick: () => { if (!disabled) onSelect?.(index) },
      }, [
        el('span', { class: 'ui-step__number', text: String(index + 1) }),
        el('span', { class: 'ui-step__label', text: step.title || step.label }),
      ]),
    ])
  }))
}

/** 迷你分布图：提供柱形、基线、刻度和均值标记。 */
export function miniBarChart({ title, meta = '', values = [], mean = null, meanLabel = '', ariaLabel = '', format = (item) => String(item) } = {}) {
  const plot = el('div', { class: 'ui-chart__plot', role: 'img', 'aria-label': ariaLabel || title }, [
    mean === null ? null : el('i', { class: 'ui-chart__mean', style: `--ui-mean:${Math.max(0, Math.min(100, mean * 100))}%` }),
    ...values.map((value, index) => el('span', {
      style: `--ui-bar:${Math.max(8, Math.round(value * 100))}%`,
      title: `第 ${index + 1} 项：${format(value)}`,
    })),
  ].filter(Boolean))
  return el('div', { class: 'ui-chart' }, [
    el('div', { class: 'ui-chart__head' }, [
      el('div', {}, [
        el('strong', { text: title }),
        meta ? el('span', { text: meta }) : null,
      ].filter(Boolean)),
      meanLabel ? statusBadge({ label: meanLabel, tone: 'warn' }) : null,
    ].filter(Boolean)),
    plot,
    el('div', { class: 'ui-chart__axis' }, [el('span', { text: '0%' }), el('span', { text: '50%' }), el('span', { text: '100%' })]),
  ])
}

/** 统一概率树：根节点、分支连接线和分支内节点。 */
export function probabilityTree({ ariaLabel = '概率树', root, branches = [] } = {}) {
  return el('div', { class: 'ui-tree', role: 'img', 'aria-label': ariaLabel }, [
    el('div', { class: 'ui-tree__root' }, [
      el('span', { text: root.label }),
      el('strong', { text: String(root.value) }),
    ]),
    el('div', { class: 'ui-tree__branches' }, branches.map((branch) => el('div', {
      class: `ui-tree__branch ${branch.tone ? `ui-tree__branch--${branch.tone}` : ''}`.trim(),
    }, branch.nodes.map((item) => el('div', { class: 'ui-tree__node' }, [
      el('span', { text: item.label }), el('strong', { text: String(item.value) }),
    ]))))),
  ])
}

/**
 * 图表 —— ★ **本轮只有占位**：图表实现属后续工作包（`docs/03 §5.1` 的组件清单里有它，
 * 但 W0a 的判据只要"组件骨架可用"）。调用它会得到一个写明"未实现"的占位块。
 * @param {{ title?: string }} [options]
 * @returns {HTMLElement}
 */
export function chart({ title = '图表' } = {}) {
  return el('div', { class: 'chart-placeholder', role: 'img', 'aria-label': `${title}（未实现）` }, [
    text(`${title}：组件骨架已就位，渲染实现属后续工作包`),
  ])
}

/** 把字符串 / 节点 / 数组统一成节点数组。 */
function asNodes(value) {
  if (Array.isArray(value)) return value.map((item) => (item instanceof Node ? item : text(item)))
  return [value instanceof Node ? value : text(value)]
}
