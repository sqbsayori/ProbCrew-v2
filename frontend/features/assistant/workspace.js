/** 学习助手右侧 Artifact 工作栏：按真实工具产物动态生成标签页。 */
import { el, mount } from '../../core/dom.js'
import {
  assistantArtifactCard,
  emptyState,
  evidenceCard,
  skeleton,
} from '../../components/index.js'
import { createCaseRuntime } from '../../components/case-runtime.js'
import { createVisualizationRuntime } from '../../components/visualization-runtime.js'

const TYPE_ORDER = ['evidence', 'case', 'visualization', 'catalog', 'table']
const TYPE_LABELS = {
  evidence: '证据',
  case: '案例',
  visualization: '可视化',
  catalog: '资源',
  table: '表格',
}

export function artifactCategory(artifact) {
  if (!artifact || typeof artifact !== 'object') return ''
  if (artifact.artifact_kind === 'tool_result') return 'catalog'
  return TYPE_ORDER.includes(artifact.artifact_kind) ? artifact.artifact_kind : ''
}

export function availableArtifactKinds(artifacts = []) {
  return TYPE_ORDER.filter((kind) => artifacts.some((artifact) => artifactCategory(artifact) === kind))
}

export function workspaceTabs(artifacts, activeKind, onSelect, { extraKinds = [] } = {}) {
  const kinds = TYPE_ORDER.filter((kind) => (
    availableArtifactKinds(artifacts).includes(kind) || extraKinds.includes(kind)
  ))
  return el('div', { class: 'assistant-workspace__tabs', role: 'tablist', 'aria-label': '本轮产物类型' }, kinds.map((kind) => el('button', {
    class: 'assistant-workspace__tab',
    type: 'button',
    role: 'tab',
    'aria-selected': String(kind === activeKind),
    dataset: { artifactKind: kind },
    text: TYPE_LABELS[kind],
    onclick: () => onSelect?.(kind),
  })))
}

export function workspaceBrowserTabs(tabs = [], activeTabId = '', { onActivate, onClose } = {}) {
  return el('div', { class: 'assistant-workspace__browser-tabs', role: 'tablist', 'aria-label': '已打开资源' }, tabs.map((tab) => el('div', {
    class: 'assistant-workspace__browser-tab',
    dataset: { active: String(tab.id === activeTabId) },
    role: 'presentation',
  }, [
    el('button', {
      class: 'assistant-workspace__browser-tab-main',
      type: 'button',
      role: 'tab',
      'aria-selected': String(tab.id === activeTabId),
      title: tab.title,
      text: tab.title,
      onclick: () => onActivate?.(tab.id),
    }),
    el('button', {
      class: 'assistant-workspace__browser-tab-close',
      type: 'button',
      'aria-label': `关闭 ${tab.title}`,
      title: '关闭',
      text: '×',
      onclick: (event) => { event.stopPropagation(); onClose?.(tab.id) },
    }),
  ])))
}
function runtimeHost() {
  return el('div', { class: 'assistant-workspace__runtime' }, [skeleton({ lines: 4 })])
}

function artifactContent(artifact, resource = null) {
  const category = artifactCategory(artifact)
  if (category === 'evidence') {
    const items = Array.isArray(artifact.payload?.items) ? artifact.payload.items : []
    return el('div', { class: 'assistant-workspace__evidence' }, items.map((item) => evidenceCard({
      ...item,
      excerpt: item.quote || item.snippet || '',
      snippet: item.snippet || item.quote || '',
    }, { collapsed: false, compact: false })))
  }
  if (category === 'case') {
    const host = runtimeHost()
    const caseId = resource?.item?.case_id || artifact.payload?.case_id
    if (caseId) void createCaseRuntime({ host, caseId })
    return host
  }
  if (category === 'visualization') {
    const host = runtimeHost()
    void createVisualizationRuntime({ host, spec: artifact.payload })
    return host
  }
  if (category === 'catalog' && resource?.type === 'case' && resource.item?.case_id) {
    const host = runtimeHost()
    void createCaseRuntime({ host, caseId: resource.item.case_id })
    return host
  }
  if (category === 'catalog' && resource?.type === 'visualization' && resource.item?.asset_id) {
    const host = runtimeHost()
    void createVisualizationRuntime({ host, asset: resource.item })
    return host
  }
  return assistantArtifactCard(artifact, {})
}

export function renderWorkspaceBody(artifacts = [], activeKind = '', { resource = null } = {}) {
  if (resource) {
    const parent = artifacts.find((artifact) => artifact.artifact_id === resource.parentArtifactId) || artifacts[0]
    if (parent) return el('div', { class: 'assistant-workspace__content' }, [artifactContent(parent, resource)].filter(Boolean))
  }
  const visible = artifacts.filter((artifact) => artifactCategory(artifact) === activeKind)
  if (!visible.length) return emptyState({ title: '本轮暂无产物', hint: '完成一次工具调用后会在这里展示。' })
  return el('div', { class: 'assistant-workspace__content' }, visible.map((artifact) => artifactContent(artifact)).filter(Boolean))
}
export function renderWorkspaceTab(tab) {
  if (!tab?.artifact) return emptyState({ title: '当前暂无资源', hint: '从对话中的证据、案例或可视化卡点击“在右栏显示”。' })
  return el('div', { class: 'assistant-workspace__content' }, [artifactContent(tab.artifact, tab.resource)].filter(Boolean))
}