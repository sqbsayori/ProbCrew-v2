/** 浏览器式学习助手资源 tabs；按用户保存在当前浏览器。 */
const WORKSPACE_KEY_PREFIX = 'probc v2.assistant.workspace.v1'
const MAX_TABS = 20

function key(userId) {
  return `${WORKSPACE_KEY_PREFIX}:${userId || 'anonymous'}`
}

function kindOf(artifact, resource) {
  if (resource?.type === 'case' || resource?.type === 'visualization') return resource.type
  if (artifact?.artifact_kind === 'tool_result') return ''
  return ['evidence', 'case', 'visualization', 'table'].includes(artifact?.artifact_kind)
    ? artifact.artifact_kind
    : ''
}

function titleOf(artifact, resource) {
  if (resource?.item?.display_label) return String(resource.item.display_label)
  if (resource?.item?.title) return String(resource.item.title)
  if (artifact?.payload?.title) return String(artifact.payload.title)
  if (resource?.item?.case_id) return String(resource.item.case_id)
  return '课程资源'
}

function identityOf(artifact, resource) {
  if (resource?.type === 'case' && resource.item?.case_id) return `case:${resource.item.case_id}`
  if (resource?.type === 'visualization' && resource.item?.asset_id) return `visualization:${resource.item.asset_id}`
  if (artifact?.artifact_kind === 'case' && artifact.payload?.case_id) return `case:${artifact.payload.case_id}`
  if (artifact?.artifact_kind === 'visualization' && artifact.payload?.visualization_id) return `visualization:${artifact.payload.visualization_id}`
  return `artifact:${artifact?.artifact_id || `${Date.now()}-${Math.random().toString(36).slice(2)}`}`
}

function normalizeTab(value) {
  if (!value || typeof value !== 'object' || !value.artifact || typeof value.artifact !== 'object') return null
  const kind = ['evidence', 'case', 'visualization', 'table'].includes(value.kind) ? value.kind : ''
  if (!kind) return null
  return {
    id: String(value.id || identityOf(value.artifact, value.resource)).slice(0, 180),
    kind,
    title: String(value.title || titleOf(value.artifact, value.resource)).slice(0, 160),
    artifact: value.artifact,
    resource: value.resource && typeof value.resource === 'object' ? value.resource : null,
  }
}

export function loadWorkspaceState(userId) {
  try {
    const parsed = JSON.parse(localStorage.getItem(key(userId)) || '{}')
    const tabs = (Array.isArray(parsed.tabs) ? parsed.tabs : []).map(normalizeTab).filter(Boolean).slice(-MAX_TABS)
    const activeTabId = tabs.some((tab) => tab.id === parsed.activeTabId)
      ? String(parsed.activeTabId)
      : tabs.at(-1)?.id || ''
    return { tabs, activeTabId, open: Boolean(parsed.open) }
  } catch {
    return { tabs: [], activeTabId: '', open: false }
  }
}

export function saveWorkspaceState(userId, { tabs = [], activeTabId = '', open = false } = {}) {
  try {
    localStorage.setItem(key(userId), JSON.stringify({
      tabs: tabs.map(normalizeTab).filter(Boolean).slice(-MAX_TABS),
      activeTabId,
      open: Boolean(open),
    }))
  } catch {
    /* 隐私模式下只保留当前页面内存状态。 */
  }
}

export function addOrActivateTab(tabs, artifact, resource = null) {
  const id = identityOf(artifact, resource)
  const existing = tabs.find((tab) => tab.id === id)
  if (existing) return { tabs, tab: existing, created: false }
  const tab = normalizeTab({
    id,
    kind: resource?.type || kindOf(artifact, resource),
    title: titleOf(artifact, resource),
    artifact,
    resource,
  })
  if (!tab) return { tabs, tab: null, created: false }
  return { tabs: [...tabs, tab].slice(-MAX_TABS), tab, created: true }
}

export function removeWorkspaceTab(tabs, id) {
  return tabs.filter((tab) => tab.id !== id)
}

export { MAX_TABS }