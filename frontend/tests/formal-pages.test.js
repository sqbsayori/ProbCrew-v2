import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const root = join(here, '..')

async function read(path) {
  return readFile(join(root, path), 'utf8')
}

test('formal settings and assistant use viewport page modes', async () => {
  const html = await read('index.html')
  const app = await read('styles/app.css')
  const tokens = await read('styles/tokens.css')
  assert.match(html, /route\.path === '\/assistant' \? 'assistant'/)
  assert.match(html, /route\.path === '\/settings' \? 'settings'/)
  assert.match(html, /route\.path === '\/visualizations' \? 'visualizations'/)
  assert.match(app, /body\[data-page-mode="settings"\],[\s\S]*?overflow: hidden;/)
  assert.match(app, /data-page-mode="visualizations"[\s\S]*?overflow-y: auto;/)
  assert.match(app, /\.app-shell\[data-page-mode="assistant"\] \.app-main \{ overflow: hidden; \}/)
  assert.match(app, /\.app-sticky-head \{\s*position: sticky;\s*z-index: 9;\s*top: 0;/)
  assert.match(tokens, /--layout-content-max: 1040px/)
  assert.match(tokens, /--layout-page-gutter: 32px/)
})

test('formal settings keeps four tabs and isolates provider failures', async () => {
  const js = await read('features/settings/index.js')
  const css = await read('features/settings/styles.css')
  for (const tab of ['appearance', 'model', 'privacy', 'account']) {
    assert.match(js, new RegExp(`id: '${tab}'`))
  }
  assert.match(js, /panel\.id = `settings-panel-\$\{id\}`/)
  assert.match(js, /if \(value === 'notice'\) return 'privacy'/)
  assert.match(js, /get\('\/api\/model\/providers', \{ silent: true \}\)/)
  assert.match(js, /模型供应商清单暂不可用，其他设置仍可正常使用/)
  assert.doesNotMatch(js, /if \(!providers\.length\) throw new Error\('供应商清单为空'\)/)
  assert.match(js, /settings-range-label/)
  assert.match(js, /settings-sticky app-sticky-head/)
  assert.match(js, /settings-form--model/)
  assert.match(js, /模型凭据（X-Model-Key）/)
  assert.match(js, /端点仍未验证/)
  assert.doesNotMatch(js, /settings-sidebar-collapsed/)
  assert.doesNotMatch(js, /statusBadge\(\{ label: '待自检'/)
  assert.match(css, /padding-block: 0 var\(--layout-page-gutter\)/)
  assert.match(css, /\.settings-sticky \{[^}]*padding: calc\(var\(--layout-page-gutter\) \+ var\(--space-1\)\)/)
  assert.match(css, /\.settings-form--model \{ display: grid; grid-template-columns: repeat\(2, minmax\(0, 1fr\)\);/)
})

test('formal assistant keeps the fixed thread, composer, and keyboard-resizable evidence panel', async () => {
  const js = await read('features/assistant/index.js')
  const css = await read('features/assistant/styles.css')
  assert.match(js, /'data-assistant-messages': ''/)
  assert.match(js, /new ResizeObserver\(syncInsets\)/)
  assert.match(js, /--assistant-composer-inset/)
  assert.match(js, /assistant-head app-sticky-head/)
  assert.match(js, /assistant-thread__messages/)
  assert.doesNotMatch(js, /--assistant-head-inset/)
  assert.match(js, /class: 'assistant-workspace__resizer'/)
  assert.match(js, /event\.key === 'ArrowLeft'/)
  assert.match(js, /dblclick/)
  assert.match(js, /assistant-composer__send/)
  assert.match(js, /assistant-model-name/)
  assert.match(js, /assistantArtifactList/)
  assert.match(js, /compact: true/)
  assert.match(js, /课程证据/)
  assert.match(js, /教材原文、页码与命中片段。/)
  assert.doesNotMatch(js, /查看知识点/)
  assert.doesNotMatch(js, /模型设置/)
  assert.match(css, /\.assistant-thread \{[\s\S]*?position: absolute;[\s\S]*?overflow-y: auto;/)
  assert.doesNotMatch(css, /--assistant-head-inset/)
  assert.match(css, /\.assistant-composer \{[\s\S]*?position: absolute;/)
  assert.match(css, /\.assistant-workspace__resizer \{ position: absolute;/)
  assert.match(css, /\.assistant-artifact \{/)
  assert.match(css, /\.assistant-composer__send \{/)
  assert.doesNotMatch(css, /scrollbar-gutter: stable both-edges/)
})

test('assistant artifact contract and renderer cover the four approved embedded kinds', async () => {
  const contract = JSON.parse(await read('../contracts/assistant.schema.json'))
  const renderer = await read('components/assistant-artifact.js')
  assert.equal(contract.version, 'v1.3')
  for (const kind of ['evidence', 'case', 'visualization', 'table']) {
    assert.ok(contract.definitions.assistantArtifact.properties.artifact_kind.enum.includes(kind))
    assert.match(renderer, new RegExp(`artifact_kind === '${kind}'`))
  }
  assert.ok(contract.definitions.assistantEvidencePayload)
  assert.ok(contract.definitions.assistantTablePayload)
  assert.match(renderer, /artifact_kind === 'table'/)
  assert.doesNotMatch(renderer, /innerHTML/)
})

test('assistant conversation history persists per user until new conversation', async () => {
  const source = await read('features/assistant/index.js')
  assert.match(source, /probc v2\.assistant\.history\.v1/)
  assert.match(source, /user\(\)\?\.user_id/)
  assert.match(source, /let history = loadAssistantHistory\(\)/)
  assert.match(source, /saveAssistantHistory\(history\)/)
  assert.match(source, /clearAssistantHistory\(\)/)
  assert.match(source, /const intro = !active && !history\.length/)
  assert.match(source, /rememberCurrent\(state\.phase\)/)
  assert.match(source, /rememberCurrent\('error'/)
  assert.match(source, /function historyFallback/)
  assert.equal((source.match(/从课程证据开始提问/g) || []).length, 1)
})

test('visualization page reuses the shared shell, cards and fields', async () => {
  const source = await read('features/visualizations/index.js')
  const css = await read('features/visualizations/styles.css')
  assert.match(source, /visualization-page page-shell/)
  assert.match(source, /visualization-detail page-shell/)
  assert.match(source, /resourceCard\(\{/)
  assert.match(source, /formField\(/)
  assert.match(source, /searchBar\(\{/)
  assert.match(source, /formulaSurface\(\{/)
  assert.match(source, /ui-resource-grid/)
  assert.doesNotMatch(source, /visualization-card|visualization-field__input/)
  assert.match(css, /\.visualization-page__head \.page__title \{ font-size: var\(--font-size-xl\);/)
  assert.doesNotMatch(css, /max-width: var\(--layout-content-wide\)/)
})

test('continuous distribution charts pass the computed series item to the distribution resolver', async () => {
  const source = await read('components/visualization.js')
  assert.match(source, /itemDistribution\(item\), selectedX, item\.series\.parameters/)
  assert.doesNotMatch(source, /itemDistribution\(item\.series\)/)
})
