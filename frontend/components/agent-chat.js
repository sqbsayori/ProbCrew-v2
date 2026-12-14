/** 学习助手对话展示组件：头像、消息气泡和可折叠工具轨迹。 */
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
})

function traceName(tool) {
  const raw = String(tool || '工具')
  const label = TOOL_LABELS[raw]
  return label ? `${label}（${raw}）` : raw
}

function traceLabel(item) {
  const duration = Number.isFinite(Number(item?.duration_ms)) ? ` · ${Math.round(Number(item.duration_ms))}ms` : ''
  const count = Number.isFinite(Number(item?.result_count)) ? ` · ${item.result_count} 条` : ''
  const reason = item?.status !== 'running' && item?.status !== 'ok' && item?.reason ? ` · ${item.reason}` : ''
  return `${traceName(item?.tool)}${count}${duration}${reason}`
}

export function agentToolTrace({ trace = [], plan = null, running = false } = {}) {
  if (!Array.isArray(trace) || !trace.length) return null
  const task = String(plan?.summary || '').trim()
  const summary = task
    ? `${task} · ${running ? `正在执行 ${trace.length} 个工具…` : `已完成 ${trace.length} 个工具调用`}`
    : (running ? `正在执行 ${trace.length} 个工具…` : `已完成 ${trace.length} 个工具调用`)
  return el('details', { class: 'agent-tool-trace', open: running }, [
    el('summary', { text: summary }),
    el('ol', { class: 'agent-tool-trace__list' }, trace.map((item) => el('li', {
      class: 'agent-tool-trace__item',
      dataset: { status: item.status || 'failed' },
    }, [
      el('span', { class: 'agent-tool-trace__dot', 'aria-hidden': 'true' }),
      el('span', { class: 'agent-tool-trace__label', text: traceLabel(item) }),
    ]))),
  ])
}