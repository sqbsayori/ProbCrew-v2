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
    assert.doesNotMatch(html, /(?:src|href)="https?:\/\//)
  }
})

test('component preview includes interactive states and teaching content', async () => {
  const html = await read('components.html')
  for (const marker of [
    'data-font-scale', 'data-font-weight', 'data-action="open-modal"',
    'data-action="open-drawer"', 'data-action="toast"', 'data-tabs',
    'data-table-filter', 'data-katex', 'data-action="save-icon"',
    'data-action="choice-select"', 'data-choice-group', 'data-parameter-control',
    'ui-resource-card', 'ui-choice-group', 'ui-feedback--danger',
    'ui-formula', 'ui-formula__title', 'ui-resource-card__knowledge',
    'ui-step-progress', 'ui-chart', 'ui-tree',
    'pv-modal__body', 'pv-modal__footer', 'pv-popover__body', 'pv-popover__footer',
    'data-reasoning-demo', 'data-reasoning-track', 'data-action="replay-reasoning"',
    'pv-process__ticker', 'data-reasoning-answer',
  ]) assert.ok(html.includes(marker), marker)
  for (const marker of ['pv-embed-card--rag', 'pv-embed-card--visualization', 'pv-embed-card--case', 'pv-embed-card--table']) {
    assert.ok(html.includes(marker), marker)
  }
  assert.doesNotMatch(html, /内容哈希|6c957b63cf80/)
  assert.doesNotMatch(html, /现实情境/)
  assert.doesNotMatch(html, /class="pv-artifact"/)
  assert.doesNotMatch(html, /ui-resource-card__(?:body|meta|question)/)
  assert.doesNotMatch(html, /ui-feedback__icon/)
  assert.doesNotMatch(html, /ui-badge--muted">(?:案例|可视化)</)
  assert.match(html, /RAG · 课程证据/)
})

test('reasoning process preview shows a two-line ticker and auto-collapses', async () => {
  const html = await read('components.html')
  const js = await read('preview.js')
  const css = await read('styles/preview.css')
  assert.match(html, /13 · 学习助手过程 · 2 行滚动思考/)
  assert.ok(html.includes('思考和工具并列作为“过程”中的步骤'))
  assert.match(js, /const REASONING_PREVIEW_LINES = Object\.freeze/)
  assert.match(js, /function initializeReasoningDemos/)
  assert.match(js, /window\.setInterval\(advance, 900\)/)
  assert.match(js, /root\.addEventListener\('reasoning-replay', start\)/)
  assert.match(js, /setExpanded\(false\)/)
  assert.match(css, /\.pv-process__ticker \{[\s\S]*?height: calc\(var\(--pv-ticker-line\) \* 2\)[\s\S]*?overflow: hidden;/)
  assert.match(css, /\.pv-process__ticker\.is-scrolling \.pv-process__ticker-track \{ transform: translateY\(calc\(var\(--pv-ticker-line\) \* -1\)\); \}/)
})

test('shell preview includes main-view settings and assistant workspace panel', async () => {
  const html = await read('shell.html')
  for (const marker of [
    'data-shell-layout', 'data-sidebar-resizer', 'data-action="toggle-sidebar"',
    'data-account-menu', 'data-action="toggle-account-menu"', 'pv-account-chevron',
    'data-shell-sidebar-toggle', 'data-sidebar-backdrop',
    'data-demo-view="profile"', 'data-demo-view="assistant"', 'data-agent-thread',
    'pv-context-ring', 'data-settings-tabs', 'data-settings-tab="appearance"',
    'data-settings-tab="model"', 'data-settings-tab="privacy"', 'data-settings-tab="account"',
    'settings-panel-appearance', 'settings-panel-model', 'settings-panel-privacy', 'settings-panel-account',
    'data-settings-head', 'data-settings-sticky', 'pv-settings-panels',
    'data-agent-messages', 'pv-agent-thread__content',
    'pv-tool-dot--failed', 'data-demo-view="settings"', 'data-action="show-settings-view"',
    'data-workspace-panel', 'data-panel-resizer', 'data-panel-kind',
    'data-action="open-workspace-panel"', 'data-workspace-backdrop',
    'data-assistant-panel-width', 'pv-icon-control', 'pv-hero-copy',
    'pv-card__badges', 'pv-card-list', 'pv-learning-card--action',
    'pv-profile-hero__badge',
  ]) assert.ok(html.includes(marker), marker)
  const sidebar = html.match(/<nav class="pv-nav">([\s\S]*?)<\/nav>/)?.[1] ?? ''
  assert.match(sidebar, /data-nav-label="首页"/)
  assert.doesNotMatch(sidebar, /data-nav-label="设置"/)
  assert.doesNotMatch(sidebar, /data-nav-label="错题本"/)
  assert.match(html, /data-action="show-settings-view"/)
  assert.doesNotMatch(html, /会话历史|data-history-list|data-action="continue-history"/)
  assert.doesNotMatch(html, /href="components.html">查看组件基线/)
  assert.doesNotMatch(html, /pv-settings-hero/)
  assert.doesNotMatch(html, /工作栏 · 当前产物/)
  const settingsHead = html.match(/<header class="pv-settings-head"[\s\S]*?<\/header>/)?.[0] ?? ''
  const agentHead = html.match(/<header class="pv-agent-head"[\s\S]*?<\/header>/)?.[0] ?? ''
  assert.doesNotMatch(settingsHead, /pv-badge/)
  assert.doesNotMatch(agentHead, /pv-badge/)
  assert.match(agentHead, /<h1 id="agent-preview-title">学习助手<\/h1>/)
  assert.doesNotMatch(html, /settings-drawer|pv-designer|open-settings-drawer/)
  assert.doesNotMatch(html, /pv-sidebar-head|pv-mobile-menu|toggle-mobile-sidebar/)
  assert.match(html, /<h1 id="home-title">下午好，林同学。今天从弄清楚“随机变量”开始<\/h1>/)
  assert.doesNotMatch(html, /pv-badge pv-badge--info">下午好，林同学/)
  assert.match(html, /<div class="pv-card__badges"><span class="pv-chip">预计 18 分钟<\/span><span class="pv-badge pv-badge--info">第二章<\/span><\/div>/)
  const profileHero = html.match(/<div class="pv-profile-hero">([\s\S]*?)<\/div><\/div>/)?.[0] ?? ''
  assert.ok(profileHero.includes('pv-profile-hero__badge'))
  assert.doesNotMatch(profileHero, /打开设置/)
})

test('non-token preview CSS contains no hardcoded color literals', async () => {
  const css = await read('styles/preview.css')
  assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b/i)
  assert.doesNotMatch(css, /\b(?:rgb|rgba|hsl|hsla|oklch|color-mix)\(/i)
  assert.match(css, /\.pv-learning-card--progress \.pv-progress/)
  assert.match(css, /\.pv-message--user \{ flex-direction: row-reverse; \}/)
  assert.match(css, /\.pv-modal \{ display: grid;/)
  assert.match(css, /\.pv-modal__footer \{ display: flex; flex-wrap: wrap; justify-content: flex-start;/)
  assert.match(css, /\.pv-popover__description \{ margin: 0; color: var\(--pv-text-muted\); font-size: var\(--pv-font-sm\);/)
  assert.match(css, /\.pv-icon-control \{ display: inline-grid;/)
  assert.match(css, /padding-inline-start: var\(--pv-secondary-indent\)/)
  assert.match(css, /min-height: 32px; padding: 4px 10px;/)
  assert.match(css, /\.pv-agent-workspace\[data-panel-open="true"\] \{ grid-template-columns: minmax\(520px, 1fr\)/)
  assert.match(css, /\.pv-message--user \.pv-message__body \{ width: fit-content; max-width: min\(72%, 760px\);/)
  assert.match(css, /scrollbar-color: var\(--pv-scrollbar-thumb\) transparent/)
  assert.match(css, /\.pv-workspace-panel \{ position: relative; display: none; min-width: 0; min-height: 0; padding: 0; overflow-x: hidden; overflow-y: auto;/)
  assert.match(css, /body\[data-preview-page="shell"\] \{[\s\S]*?overflow: hidden;/)
  assert.match(css, /\.pv-shell-main \{[\s\S]*overflow-y: auto;/)
  assert.match(css, /\.pv-shell-main::-webkit-scrollbar-button,[\s\S]*display: none;/)
  assert.doesNotMatch(css, /scrollbar-gutter: stable both-edges/)
  assert.match(css, /\.pv-settings-sticky \{ position: sticky; z-index: 9; top: 0;/)
  assert.match(css, /\.pv-settings-panels \{ display: grid;/)
  assert.doesNotMatch(css, /\.pv-settings-hero/)
  assert.match(css, /\.pv-settings-tabbar \{ position: relative;/)
  assert.match(css, /\.pv-settings-tab\[aria-selected="true"\]/)
  assert.match(css, /\.pv-settings-panel\[hidden\] \{ display: none; \}/)
  assert.match(css, /\.pv-settings-summary \{ display: grid; grid-template-columns: repeat\(3, minmax\(0, 1fr\)\);/)
  assert.match(css, /\.pv-learning-card--compact \{ min-height: 0; \}/)
  assert.match(css, /\.pv-card__badges \{ display: flex;/)
  assert.match(css, /\.pv-agent-main \{ --pv-agent-head-inset: 146px; --pv-agent-composer-inset: 214px; position: relative;/)
  assert.match(css, /\.pv-agent-thread \{ position: absolute; inset: 0;[\s\S]*overflow-y: auto;/)
  assert.match(css, /\.pv-agent-thread__content \{ display: grid;/)
  assert.match(css, /\.pv-agent-composer \{ position: absolute;/)
  assert.match(css, /\.pv-shell-sidebar \{ grid-area: sidebar;.*overflow-x: hidden;/)
  assert.match(css, /\.pv-sidebar-resizer \{ position: absolute; top: 0; right: 0;/)
  assert.match(css, /\.pv-panel-resizer \{ position: absolute; z-index: 2; top: 0; bottom: 0; left: 0;/)
  assert.match(css, /\.ui-resource-card \{[\s\S]*?min-height: 190px;/)
  assert.match(css, /\.ui-choice\[aria-checked="true"\]/)
  assert.match(css, /\.ui-feedback--danger/)
  assert.match(css, /\.ui-formula__title \{ font-size: var\(--pv-font-lg\); font-weight: 700;/)
  assert.match(css, /\.ui-chart__plot \{ position: relative;/)
  assert.match(css, /\.ui-tree__branches \{ position: relative;/)
  const tokens = await read('styles/tokens.css')
  assert.match(tokens, /--pv-page-gutter: 32px;/)
  assert.match(css, /\.pv-workspace-panel__head \{ position: sticky; z-index: 3; top: 0;/)
  assert.match(css, /\.pv-workspace-panel__head h2 \{ display: flex; min-height: var\(--pv-target\); align-items: center;/)
  assert.doesNotMatch(css, /\.pv-toast__close/)
  assert.match(css, /align-self: stretch;/)
})

test('preview state persists and the assistant workspace panel remains keyboard operable', async () => {
  const js = await read('preview.js')
  const css = await read('styles/preview.css')
  assert.match(js, /function positionToastRegion/)
  assert.match(js, /ResizeObserver/)
  assert.match(js, /const STORAGE_KEY = 'probc v2\.preview\.preferences\.v1'/)
  assert.match(js, /const TOAST_DURATION = Object\.freeze\(\{ info: 1500, success: 2000, warning: 3000, danger: 4000 \}\)/)
  assert.doesNotMatch(js, /persistent|pv-toast__close/)
  assert.match(js, /function syncSidebarToggle/)
  assert.match(js, /function openWorkspacePanel/)
  assert.match(js, /function closeWorkspacePanel/)
  assert.match(js, /function setAssistantPanelWidth/)
  assert.match(js, /function initializeTabKeyboard/)
  assert.match(js, /function initializeChoiceGroups/)
  assert.match(js, /function initializeParameterControls/)
  assert.match(js, /action === 'choice-select'/)
  assert.match(js, /function resetPreviewScroll/)
  assert.match(js, /function initializeAgentInsets/)
  assert.match(js, /function syncAgentInsets/)
  assert.match(js, /ResizeObserver\(syncAgentInsets\)/)
  assert.match(js, /event\.key === 'ArrowRight'/)
  assert.match(js, /event\.key === 'ArrowLeft'/)
  assert.doesNotMatch(js, /window\.scrollTo/)
  assert.match(css, /width: fit-content/)
  assert.match(css, /overflow-wrap: anywhere/)
  assert.match(css, /\.pv-panel-resizer/)
  assert.doesNotMatch(css, /\.pv-(?:sidebar|panel)-resizer::after/)
  assert.match(css, /@media \(max-width: 1279px\)/)
})

test('journey preview copies the formal shell and uses production assistant styles', async () => {
  const html = await read('journey.html')
  const js = await read('journey.js')
  const css = await read('styles/journey.css')
  for (const marker of [
    '../styles/tokens.css', '../styles/app.css', '../styles/components.css', '../styles/pages.css',
    '../features/assistant/styles.css', '../vendor/katex/katex.min.css', './styles/journey.css',
    'class="app-shell"', 'class="app-sidebar"', 'class="app-sidebar__head"',
    'class="app-sidebar__account"', 'class="app-sidebar-fab"', 'id="app-main"',
    'data-page-mode="assistant"',
  ]) assert.ok(html.includes(marker), marker)
  assert.doesNotMatch(html, /class="app-topbar"/)
  assert.doesNotMatch(html, /app-sidebar__foot/)
  assert.match(html, /m4 10 4-4 4 4/)
  assert.doesNotMatch(html, /\/api\//)
  assert.doesNotMatch(html, /(?:src|href)="https?:\/\//)
  for (const marker of [
    'assistant-page', 'assistant-workspace', 'assistant-head', 'app-sticky-head',
    'assistant-thread', 'assistant-composer', 'assistant-workspace__panel',
    'agentMessage', 'assistantArtifactList', 'formulaSurface', 'choiceGroup',
    'feedbackPanel', 'parameterControl', 'miniBarChart',
  ]) assert.ok(js.includes(marker), marker)
  assert.doesNotMatch(js, /fetch\s*\(|\/api\//)
  for (const marker of [
    'assistant-journey', 'assistant-journey__steps', 'assistant-journey__step',
    'assistant-journey-stage', 'assistant-journey-proposal', 'assistant-journey-checkpoint',
    'assistant-journey-summary', 'assistant-journey-start', 'assistant-journey__toggle',
  ]) assert.ok(js.includes(marker), marker)
  assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b/i)
  assert.doesNotMatch(css, /\b(?:rgb|rgba|hsl|hsla|oklch|color-mix)\(/i)
  assert.match(css, /@media \(max-width: 900px\)/)
  assert.match(css, /@media \(max-width: 640px\)/)
})
