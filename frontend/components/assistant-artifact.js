/** 学习助手内嵌产物卡：只消费契约字段，不执行模型生成的 HTML 或脚本。 */
import { el } from '../core/dom.js'
import { renderMixedMath } from './evidence.js'
import { visualizationChart } from './visualization.js'

function pageLabel(item) {
  if (!item?.page_start) return ''
  const end = item.page_end && item.page_end !== item.page_start ? `–${item.page_end}` : ''
  return `教材第 ${item.page_start}${end} 页`
}

function headingLabel(item) {
  if (Array.isArray(item?.heading_path) && item.heading_path.length) return item.heading_path.join(' / ')
  return String(item?.section || item?.title || '')
}

function artifactShell({ kind, title, action = null, children = [] }) {
  return el('article', {
    class: `assistant-artifact assistant-artifact--${kind}`,
    dataset: { artifactKind: kind },
  }, [
    el('header', { class: 'assistant-artifact__head' }, [
      el('strong', { class: 'assistant-artifact__title', text: title }),
      action,
    ].filter(Boolean)),
    ...children,
  ])
}

function actionButton(label, callback) {
  if (typeof callback !== 'function') return null
  return el('button', {
    class: 'assistant-artifact__action', type: 'button', text: label, onclick: callback,
  })
}

function actionLink(label, href) {
  if (!href) return null
  return el('a', {
    class: 'assistant-artifact__action', href, text: label,
  })
}

function evidenceCard(artifact, { onOpenEvidence } = {}) {
  const items = Array.isArray(artifact?.payload?.items) ? artifact.payload.items : []
  const first = items[0]
  if (!first) return null
  const meta = [first.title, pageLabel(first), headingLabel(first), items.length > 1 ? `${items.length} 条证据` : '']
    .filter(Boolean)
    .join(' · ')
  return artifactShell({
    kind: 'evidence',
    title: artifact?.payload?.title || 'RAG · 课程证据',
    action: actionButton('打开原文', onOpenEvidence),
    children: [
      el('p', { class: 'assistant-artifact__meta', text: meta }),
      el('div', { class: 'assistant-artifact__body' }, [renderMixedMath(first.quote || first.snippet || '')]),
    ],
  })
}

function visualizationCard(artifact, { onOpenArtifact } = {}) {
  const payload = artifact?.payload || {}
  if (!payload.visualization_id || !payload.kind) return null
  let chart
  try {
    chart = visualizationChart(payload)
  } catch {
    chart = el('p', { class: 'assistant-artifact__meta', text: '可视化参数暂不可用。' })
  }
  return artifactShell({
    kind: 'visualization',
    title: `可视化 · ${payload.title || '概率图'}`,
    action: typeof onOpenArtifact === 'function' ? actionButton('调整参数', () => onOpenArtifact(artifact)) : null,
    children: [chart],
  })
}

function caseCard(artifact, { onOpenArtifact } = {}) {
  const payload = artifact?.payload || {}
  if (!payload.case_id || !payload.title) return null
  return artifactShell({
    kind: 'case',
    title: `案例 · ${payload.title}`,
    action: typeof onOpenArtifact === 'function'
      ? actionButton('查看案例', () => onOpenArtifact(artifact))
      : actionLink('查看案例', `#/cases?case=${encodeURIComponent(payload.case_id)}`),
    children: [
      el('div', { class: 'assistant-artifact__body' }, [
        renderMixedMath(payload.real_world_context || payload.problem || payload.conclusion || ''),
      ]),
    ],
  })
}

function tableCard(artifact) {
  const payload = artifact?.payload || {}
  const columns = Array.isArray(payload.columns) ? payload.columns : []
  const rows = Array.isArray(payload.rows) ? payload.rows : []
  if (!payload.title || !columns.length) return null
  const table = el('table', { class: 'table assistant-artifact__table' }, [
    ...(payload.caption ? [el('caption', { class: 'assistant-artifact__meta', text: payload.caption })] : []),
    el('thead', {}, [
      el('tr', {}, columns.map((column) => el('th', {
        scope: 'col', text: column.label, dataset: { align: column.align || 'left' },
      }))),
    ]),
    el('tbody', {}, rows.map((row) => el('tr', {}, (row.cells || columns.map(() => '')).map((value, index) => el('td', {
      dataset: { align: columns[index]?.align || 'left' },
    }, [renderMixedMath(value)]))))),
  ])
  return artifactShell({
    kind: 'table',
    title: `对比表 · ${payload.title}`,
    children: [el('div', { class: 'table-wrap', role: 'region', 'aria-label': '可横向滚动的数据表', tabindex: '0' }, [table])],
  })
}

export function assistantArtifactCard(artifact, options = {}) {
  if (!artifact || artifact.contract_type !== 'assistant_artifact') return null
  if (artifact.artifact_kind === 'evidence') return evidenceCard(artifact, options)
  if (artifact.artifact_kind === 'visualization') return visualizationCard(artifact, options)
  if (artifact.artifact_kind === 'case') return caseCard(artifact, options)
  if (artifact.artifact_kind === 'table') return tableCard(artifact, options)
  return null
}

export function assistantArtifactList(artifacts, options = {}) {
  const cards = (Array.isArray(artifacts) ? artifacts : [])
    .map((artifact) => assistantArtifactCard(artifact, options))
    .filter(Boolean)
  if (!cards.length) return null
  return el('div', { class: 'assistant-artifacts' }, cards)
}
