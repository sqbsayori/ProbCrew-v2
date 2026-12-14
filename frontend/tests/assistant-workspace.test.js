import test from 'node:test'
import assert from 'node:assert/strict'
import {
  addOrActivateTab,
  loadWorkspaceState,
  removeWorkspaceTab,
  saveWorkspaceState,
} from '../features/assistant/workspace-state.js'

const storage = new Map()
globalThis.localStorage = {
  getItem: (key) => storage.get(key) ?? null,
  setItem: (key, value) => storage.set(key, String(value)),
  removeItem: (key) => storage.delete(key),
}

function artifact(id, kind = 'evidence') {
  return { contract_type: 'assistant_artifact', artifact_id: id, artifact_kind: kind, payload: { title: id } }
}

test('workspace tabs reuse the same resource and support closing', () => {
  const first = addOrActivateTab([], artifact('evidence:one'), null)
  assert.equal(first.created, true)
  assert.equal(first.tabs.length, 1)
  const second = addOrActivateTab(first.tabs, artifact('evidence:one'), null)
  assert.equal(second.created, false)
  assert.equal(second.tabs.length, 1)
  assert.equal(removeWorkspaceTab(second.tabs, 'artifact:evidence:one').length, 0)
})

test('workspace tabs persist open tabs and active tab per user', () => {
  const tab = addOrActivateTab([], artifact('evidence:persisted'), null).tab
  saveWorkspaceState('u1', { tabs: [tab], activeTabId: tab.id, open: true })
  const restored = loadWorkspaceState('u1')
  assert.equal(restored.open, true)
  assert.equal(restored.activeTabId, tab.id)
  assert.equal(restored.tabs.length, 1)
  assert.equal(loadWorkspaceState('u2').tabs.length, 0)
})

test('empty workspace can stay open', () => {
  saveWorkspaceState('empty', { tabs: [], activeTabId: '', open: true })
  const restored = loadWorkspaceState('empty')
  assert.equal(restored.open, true)
  assert.equal(restored.tabs.length, 0)
  assert.equal(restored.activeTabId, '')
})