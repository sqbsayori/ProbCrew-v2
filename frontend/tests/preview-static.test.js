import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const preview = join(here, '..', 'preview')

async function read(name) {
  return readFile(join(preview, name), 'utf8')
}

test('preview pages are standalone and do not call the application backend', async () => {
  for (const name of ['components.html', 'shell.html']) {
    const html = await read(name)
    assert.match(html, /styles\/tokens\.css/)
    assert.match(html, /styles\/preview\.css/)
    assert.match(html, /preview\.js/)
    assert.doesNotMatch(html, /\/api\//)
    assert.doesNotMatch(html, /https?:\/\//)
  }
})

test('component preview includes interactive states and teaching content', async () => {
  const html = await read('components.html')
  for (const marker of [
    'data-font-scale', 'data-font-weight', 'data-action="open-modal"',
    'data-action="open-drawer"', 'data-action="toast"', 'data-tabs',
    'data-table-filter', 'data-katex', 'data-action="save-icon"',
  ]) assert.ok(html.includes(marker), marker)
  for (const marker of ['pv-embed-card--rag', 'pv-embed-card--visualization', 'pv-embed-card--case', 'pv-embed-card--table']) {
    assert.ok(html.includes(marker), marker)
  }
  assert.doesNotMatch(html, /内容哈希|6c957b63cf80/)
  assert.doesNotMatch(html, /现实情境/)
  assert.doesNotMatch(html, /class="pv-artifact"/)
  assert.match(html, /RAG · 课程证据/)
})

test('shell preview includes resizable sidebar and one account-owned settings entry', async () => {
  const html = await read('shell.html')
  for (const marker of [
    'data-shell-layout', 'data-sidebar-resizer', 'data-action="toggle-sidebar"',
    'data-account-menu', 'data-action="toggle-account-menu"', 'data-designer',
    'data-action="toggle-mobile-sidebar"', 'data-sidebar-backdrop',
    'data-demo-view="profile"', 'data-demo-view="assistant"', 'data-agent-thread',
    'pv-context-ring', 'data-history-list', 'data-action="continue-history"',
    'pv-tool-dot--failed', 'aria-controls="preview-designer"',
  ]) assert.ok(html.includes(marker), marker)
  const sidebar = html.match(/<nav class="pv-nav">([\s\S]*?)<\/nav>/)?.[1] ?? ''
  assert.match(sidebar, /data-nav-label="首页"/)
  assert.doesNotMatch(sidebar, /data-nav-label="设置"/)
  assert.match(html, /data-action="open-settings-drawer"/)
})

test('non-token preview CSS contains no hardcoded color literals', async () => {
  const css = await read('styles/preview.css')
  assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b/i)
  assert.doesNotMatch(css, /\b(?:rgb|rgba|hsl|hsla|oklch|color-mix)\(/i)
  assert.match(css, /\.pv-learning-card--progress \.pv-progress/)
  assert.match(css, /\.pv-message--user \{ flex-direction: row-reverse; \}/)
})

test('toast positioning is anchored to the main workspace and keeps long text responsive', async () => {
  const js = await read('preview.js')
  const css = await read('styles/preview.css')
  assert.match(js, /function positionToastRegion/)
  assert.match(js, /ResizeObserver/)
  assert.match(js, /function collapseDesignerOnNarrowViewport/)
  assert.match(css, /width: fit-content/)
  assert.match(css, /overflow-wrap: anywhere/)
  assert.match(css, /\.pv-designer\[data-open="false"\] \{ width: auto;/)
})
